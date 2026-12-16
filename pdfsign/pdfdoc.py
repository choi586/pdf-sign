"""서명 대상 PDF: 열기, 서명 반영, 안전한 저장. (Qt에 의존하지 않는다)"""
from __future__ import annotations

import errno
import os
import tempfile
from dataclasses import dataclass

import pymupdf

from .coords import display_to_unrotated


class PdfError(Exception):
    """사용자에게 그대로 보여줄 한국어 메시지를 담는 오류."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind
        self.message = message


@dataclass
class Placement:
    """페이지에 놓인 서명 하나. 좌표는 표시 좌표(포인트), 왼쪽 위 기준."""

    page: int
    x: float
    y: float
    w: float
    h: float
    png: bytes


def _stat_sig(path: str) -> tuple[int, int]:
    st = os.stat(path)
    return st.st_mtime_ns, st.st_size


def open_pdf_bytes(data: bytes, password: str | None = None) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # 손상된 파일 등
        raise PdfError("damaged", "PDF를 열 수 없습니다. 파일이 손상되었을 수 있습니다.") from e
    if doc.needs_pass:
        if not password:
            doc.close()
            raise PdfError("password", "암호가 걸린 PDF입니다. 암호를 입력해 주세요.")
        if not doc.authenticate(password):
            doc.close()
            raise PdfError("password", "암호가 맞지 않습니다.")
    if doc.page_count < 1:
        doc.close()
        raise PdfError("damaged", "PDF에 페이지가 없습니다.")
    return doc


def hide_unsigned_fields(doc: pymupdf.Document) -> None:
    """화면 표시용 사본에서 비어 있는 전자서명 칸을 숨긴다.

    PyMuPDF는 이런 칸에 원본에 없는 빨간 "SIGN" 꼬리표를 덧그린다.
    저장에 쓰는 문서에는 부르지 않는다. 맥 "미리보기"로 서명한 PDF에는 AcroForm 없이
    칸만 들어 있으므로 is_form_pdf 로 거르지 않는다.
    """
    for page in doc:
        for w in page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_SIGNATURE]):
            if not w.is_signed:
                doc.xref_set_key(w.xref, "F", "2")  # 2 = 숨김


class TargetPdf:
    """오른쪽에 여는 서명 대상 PDF.

    파일을 통째로 메모리에 읽어 두고 화면 표시는 그 사본으로 한다.
    (Windows에서 파일을 잡고 있지 않기 위해서)
    base 는 서명을 넣기 전의 원본 내용이며, 저장할 때마다 base 에 현재 서명 전부를
    다시 반영한다. 그래서 여러 번 저장해도 서명이 중복되지 않는다.
    """

    def __init__(self, path: str, base: bytes, password: str | None):
        self.path = path
        self.base = base
        self.password = password
        self.doc = open_pdf_bytes(base, password)
        hide_unsigned_fields(self.doc)
        self.disk_sig = _stat_sig(path)

    # ---- 열기 -------------------------------------------------------------
    @classmethod
    def open(cls, path: str, password: str | None = None) -> "TargetPdf":
        try:
            with open(path, "rb") as f:
                data = f.read()
        except PermissionError as e:
            raise PdfError("locked", "PDF를 읽을 수 없습니다. 다른 프로그램에서 사용 중이거나 권한이 없습니다.") from e
        except OSError as e:
            raise PdfError("io", "PDF를 읽을 수 없습니다. 저장 장치 연결을 확인해 주세요.") from e
        self = cls(path, data, password)
        # 소유자 암호 없이 열린 편집 제한 문서는 우회하지 않는다
        if not (self.doc.permissions & pymupdf.PDF_PERM_MODIFY):
            self.doc.close()
            raise PdfError("restricted", "편집이 제한된 PDF입니다. 이 문서에는 서명을 넣을 수 없습니다.")
        return self

    @property
    def page_count(self) -> int:
        return self.doc.page_count

    @property
    def has_certificate_signature(self) -> bool:
        """인증서 기반 디지털 서명이 들어 있는지."""
        try:
            return self.doc.get_sigflags() > 0
        except Exception:
            return False

    def close(self) -> None:
        try:
            self.doc.close()
        except Exception:
            pass

    # ---- 저장 -------------------------------------------------------------
    def changed_on_disk(self) -> bool:
        try:
            return _stat_sig(self.path) != self.disk_sig
        except OSError:
            return True

    def render_with(self, placements: list[Placement]) -> pymupdf.Document:
        """base 에 서명을 반영한 새 문서를 만든다."""
        doc = open_pdf_bytes(self.base, self.password)
        apply_placements(doc, placements)
        return doc

    def save(self, placements: list[Placement], dest: str | None = None) -> None:
        """서명을 반영해 저장한다. dest 가 없으면 처음 연 파일에 덮어쓴다.

        임시 파일에 먼저 쓰고 검증한 뒤 교체하므로 실패해도 원본은 그대로다.
        """
        overwrite = dest is None or os.path.abspath(dest) == os.path.abspath(self.path)
        target = self.path if overwrite else dest
        if overwrite:
            if not os.path.exists(target):
                raise PdfError("missing", "원본 PDF를 찾을 수 없습니다. 저장 장치 연결을 확인하거나 다른 이름으로 저장해 주세요.")
            if self.changed_on_disk():
                raise PdfError("changed", "PDF가 다른 곳에서 변경되었습니다. 덮어쓰지 않았습니다. 다른 이름으로 저장해 주세요.")
            if not os.access(target, os.W_OK):
                raise PdfError("readonly", "읽기 전용 파일입니다. 다른 이름으로 저장해 주세요.")

        doc = self.render_with(placements)
        folder = os.path.dirname(os.path.abspath(target))
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix=".pdfsign-", suffix=".tmp", dir=folder)
            os.close(fd)
            doc.save(tmp, encryption=pymupdf.PDF_ENCRYPT_KEEP, deflate=True)
            doc.close()
            # 검증: 다시 열리고 페이지 수가 같은지
            with open(tmp, "rb") as f:
                written = f.read()
            check = open_pdf_bytes(written, self.password)
            ok = check.page_count == self.doc.page_count
            check.close()
            if not ok:
                raise PdfError("verify", "저장 결과를 확인하지 못해 저장을 취소했습니다. 원본은 그대로입니다.")
            os.replace(tmp, target)
            tmp = None
        except PdfError:
            raise
        except PermissionError as e:
            if overwrite:
                raise PdfError("locked", "다른 프로그램에서 이 PDF를 사용 중입니다. 해당 프로그램을 닫은 후 다시 저장해 주세요.") from e
            raise PdfError("perm", "이 위치에 저장할 권한이 없습니다. 다른 위치를 선택해 주세요.") from e
        except OSError as e:
            if e.errno == errno.ENOSPC:
                raise PdfError("space", "저장 공간이 부족합니다. 공간을 확보한 후 다시 저장해 주세요.") from e
            if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
                raise PdfError("perm", "이 위치에 저장할 권한이 없습니다. 다른 이름으로 저장해 주세요.") from e
            raise PdfError("io", "저장하지 못했습니다. 저장 장치 연결을 확인해 주세요. 원본은 그대로입니다.") from e
        except Exception as e:
            raise PdfError("save", "저장하지 못했습니다. 원본은 그대로입니다.") from e
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        if overwrite:
            self.disk_sig = _stat_sig(self.path)

    def rebind(self, path: str) -> None:
        """다른 이름으로 저장한 뒤, 그 파일을 저장 대상으로 삼는다."""
        self.path = path
        self.disk_sig = _stat_sig(path)


def apply_placements(doc: pymupdf.Document, placements: list[Placement]) -> None:
    """서명 이미지를 표준 PDF 이미지 객체로 페이지에 추가한다(페이지를 이미지로 바꾸지 않는다)."""
    xrefs: dict[bytes, int] = {}
    for p in placements:
        page = doc[p.page]
        rot = page.rotation
        # 회전·크롭 박스가 함께 있는 페이지에서도 정확하도록 회전을 잠시 0으로 두고 넣는다
        if rot:
            page.set_rotation(0)
        try:
            ux, uy, uw, uh = display_to_unrotated(
                p.x, p.y, p.w, p.h, rot, page.rect.width, page.rect.height
            )
            rect = pymupdf.Rect(ux, uy, ux + uw, uy + uh)
            xref = xrefs.get(p.png, 0)
            if xref:
                page.insert_image(rect, xref=xref, rotate=rot, keep_proportion=False)
            else:
                xrefs[p.png] = page.insert_image(
                    rect, stream=p.png, rotate=rot, keep_proportion=False
                )
        finally:
            if rot:
                page.set_rotation(rot)
