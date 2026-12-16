import os
import stat
import sys

import pymupdf
import pytest
from PIL import Image

from conftest import color_bbox, is_blue, is_red, make_guestbook, make_pdf, make_signature_png, pixels
from pdfsign import coords, imaging
from pdfsign.pdfdoc import PdfError, Placement, TargetPdf
from pdfsign.store import SignatureStore


# ---- 좌표 ---------------------------------------------------------------
def test_screen_to_points_spec_example():
    # 명세 10절: 1포인트당 2픽셀이면 100x40픽셀 -> 50x20포인트
    assert coords.screen_to_points(100, 40, 2.0) == (50, 20)


def test_trim_keeps_stroke_scale():
    w, h = coords.trimmed_screen_size(200, 100, (400, 200), (100, 50, 300, 150))
    assert (w, h) == (100, 50)


def test_fit_into_page():
    assert coords.fit_into_page(5, 5, 40, 20, 300, 400) == (0, 0, 40, 20)
    assert coords.fit_into_page(299, 399, 40, 20, 300, 400) == (260, 380, 40, 20)
    x, y, w, h = coords.fit_into_page(150, 200, 600, 200, 300, 400)
    assert (w, h) == (300, 100) and x == 0


# ---- 이미지 -------------------------------------------------------------
def test_remove_background_keeps_ink_color():
    img = make_guestbook().crop((250, 100, 750, 300)).convert("RGBA")
    out = imaging.remove_white_background(img)
    assert out.getpixel((2, 2))[3] == 0                      # 종이는 투명
    trimmed, box = imaging.trim(out)
    assert trimmed.width < img.width and trimmed.height < img.height
    opaque = [p for p in pixels(trimmed) if p[3] == 255]
    assert opaque and all(p[:3] == (15, 15, 15) for p in opaque)  # 획 색은 그대로


def test_remove_background_blue_ink():
    img = make_guestbook().crop((250, 400, 750, 600)).convert("RGBA")
    out = imaging.remove_white_background(img)
    opaque = [p for p in pixels(out) if p[3] == 255]
    assert opaque and all(p[:3] == (20, 40, 180) for p in opaque)


def test_blank_selection_has_no_bbox():
    out = imaging.remove_white_background(Image.new("RGBA", (50, 50), (250, 250, 250, 255)))
    assert imaging.content_bbox(out) is None


# ---- PDF 저장 -----------------------------------------------------------
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [False, True])
def test_placement_position_and_orientation(tmp_path, rotation, crop):
    path = make_pdf(tmp_path / "a.pdf", pages=1, rotation=rotation, crop=crop, text="")
    pdf = TargetPdf.open(path)
    pdf.save([Placement(0, 200, 300, 40, 20, make_signature_png())])
    page = pymupdf.open(path)[0]
    assert page.rotation == rotation
    red, blue = color_bbox(page, is_red), color_bbox(page, is_blue)
    assert red == pytest.approx((200, 300, 220, 320), abs=1.01)   # 왼쪽 절반
    assert blue == pytest.approx((220, 300, 240, 320), abs=1.01)  # 오른쪽 절반(뒤집히지 않음)


def test_save_overwrites_same_file_and_preserves_content(tmp_path):
    path = make_pdf(tmp_path / "한글 회의록.pdf", pages=3)
    pdf = TargetPdf.open(path)
    pdf.save([Placement(1, 100, 650, 80, 30, make_signature_png())])
    assert sorted(os.listdir(tmp_path)) == ["한글 회의록.pdf"]  # 접미사·임시 파일 없음
    doc = pymupdf.open(path)
    assert doc.page_count == 3
    assert "회의록 Meeting Minutes page 2" in doc[1].get_text()   # 텍스트 검색·복사 유지
    assert doc.get_toc() == [[1, "첫 장", 1]]                      # 책갈피 유지
    assert len(doc[1].get_images()) == 1 and len(doc[0].get_images()) == 0
    assert doc[1].rect == pymupdf.Rect(0, 0, 595, 842)


def test_repeated_save_does_not_duplicate(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    pdf = TargetPdf.open(path)
    one = Placement(0, 100, 650, 80, 30, make_signature_png())
    pdf.save([one])
    pdf.save([one])
    two = Placement(0, 300, 650, 80, 30, make_signature_png())
    pdf.save([one, two])
    assert len(pymupdf.open(path)[0].get_image_info()) == 2
    pdf.save([two])  # 저장 뒤에 하나를 지운 경우
    assert len(pymupdf.open(path)[0].get_image_info()) == 1


def test_same_image_stored_once(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    png = make_signature_png()
    TargetPdf.open(path).save([Placement(0, 100, 100, 80, 30, png), Placement(1, 100, 100, 80, 30, png)])
    doc = pymupdf.open(path)
    assert doc[0].get_images()[0][0] == doc[1].get_images()[0][0]


def test_external_change_is_not_overwritten(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    pdf = TargetPdf.open(path)
    make_pdf(path, pages=5)
    os.utime(path, ns=(1, 1))
    before = open(path, "rb").read()
    with pytest.raises(PdfError) as e:
        pdf.save([Placement(0, 100, 100, 80, 30, make_signature_png())])
    assert e.value.kind == "changed"
    assert open(path, "rb").read() == before
    assert os.listdir(tmp_path) == ["a.pdf"]


def test_read_only_file_is_protected(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    pdf = TargetPdf.open(path)
    os.chmod(path, stat.S_IREAD)
    before = open(path, "rb").read()
    try:
        if os.access(path, os.W_OK):
            pytest.skip("관리자 권한에서는 읽기 전용이 적용되지 않음")
        with pytest.raises(PdfError) as e:
            pdf.save([Placement(0, 100, 100, 80, 30, make_signature_png())])
        assert e.value.kind in ("readonly", "locked")
        assert open(path, "rb").read() == before
    finally:
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 파일 잠금")
def test_locked_file_on_windows(tmp_path):
    import msvcrt  # noqa: F401
    path = make_pdf(tmp_path / "a.pdf")
    pdf = TargetPdf.open(path)
    before = open(path, "rb").read()
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    handle = k32.CreateFileW(path, 0x80000000, 0, None, 3, 0, None)  # 공유 없이 열기
    assert handle not in (0, wintypes.HANDLE(-1).value)
    try:
        with pytest.raises(PdfError) as e:
            pdf.save([Placement(0, 100, 100, 80, 30, make_signature_png())])
        assert e.value.kind == "locked"
    finally:
        k32.CloseHandle(wintypes.HANDLE(handle))
    assert open(path, "rb").read() == before
    assert os.listdir(tmp_path) == ["a.pdf"]
    pdf.save([Placement(0, 100, 100, 80, 30, make_signature_png())])  # 잠금이 풀리면 저장됨


def test_damaged_pdf(tmp_path):
    p = tmp_path / "bad.pdf"
    p.write_bytes(b"this is not a pdf")
    with pytest.raises(PdfError) as e:
        TargetPdf.open(str(p))
    assert e.value.kind == "damaged"


def test_password_pdf(tmp_path):
    path = str(tmp_path / "enc.pdf")
    doc = pymupdf.open()
    doc.new_page()
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="1234", owner_pw="owner")
    with pytest.raises(PdfError) as e:
        TargetPdf.open(path)
    assert e.value.kind == "password"
    with pytest.raises(PdfError):
        TargetPdf.open(path, "wrong")
    pdf = TargetPdf.open(path, "owner")
    pdf.save([Placement(0, 100, 100, 80, 30, make_signature_png())])
    again = pymupdf.open(path)
    assert again.needs_pass  # 암호가 그대로 유지됨
    assert again.authenticate("1234")
    assert len(again[0].get_images()) == 1


def test_edit_restricted_pdf_is_refused(tmp_path):
    path = str(tmp_path / "restricted.pdf")
    doc = pymupdf.open()
    doc.new_page()
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="owner",
             permissions=pymupdf.PDF_PERM_PRINT)
    with pytest.raises(PdfError) as e:
        TargetPdf.open(path)
    assert e.value.kind == "restricted"


def test_save_as_keeps_original(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    before = open(path, "rb").read()
    pdf = TargetPdf.open(path)
    dest = str(tmp_path / "b.pdf")
    pdf.save([Placement(0, 100, 100, 80, 30, make_signature_png())], dest=dest)
    assert open(path, "rb").read() == before
    assert len(pymupdf.open(dest)[0].get_images()) == 1


# ---- 서명 목록 ----------------------------------------------------------
def test_store_persists_and_deletes(tmp_path):
    db = str(tmp_path / "data" / "signatures.db")
    s = SignatureStore(db)
    a = s.add("홍길동", b"png-a", 100, 40)
    b = s.add("김철수", b"png-b", 90, 30)
    s.close()
    s = SignatureStore(db)  # 재실행
    assert [x.name for x in s.list(by_name=True)] == ["김철수", "홍길동"]
    assert [x.name for x in s.list("홍")] == ["홍길동"]
    s.touch(a)
    assert s.list()[0].name == "홍길동"  # 최근 사용 우선
    s.rename(b, "김영희")
    gone = s.get(a)
    s.delete(a)
    s.close()
    assert b"png-a" not in open(db, "rb").read()  # 지운 서명 데이터가 파일에 남지 않음
    s = SignatureStore(db)
    assert [x.name for x in s.list()] == ["김영희"]
    s.restore(gone)  # 삭제 취소
    assert sorted(x.name for x in s.list()) == ["김영희", "홍길동"]


@pytest.mark.parametrize("ink", [(15, 15, 15), (150, 150, 150), (205, 205, 205), (150, 165, 225)])
def test_remove_background_does_not_fade(ink):
    """배경을 지운 서명을 흰 종이에 놓으면 연한 획도 원본만큼 진하다."""
    from PIL import ImageDraw

    big = Image.new("RGB", (1200, 600), (255, 255, 255))
    ImageDraw.Draw(big).line([(150, 400), (500, 150), (700, 450), (1050, 200)], fill=ink, width=22)
    img = big.resize((300, 150), Image.Resampling.LANCZOS)  # 가장자리가 부드러운 실제 서명처럼
    out = imaging.remove_white_background(img)
    back = Image.new("RGBA", out.size, (255, 255, 255, 255))
    back.alpha_composite(out)

    def total(im):
        return sum(255 * 3 - sum(p[:3]) for p in pixels(im.convert("RGB")))

    assert total(back) == pytest.approx(total(img), rel=0.05)  # 종이 얼룩을 지우는 몫만 허용
    for a, b in zip(pixels(img), pixels(back)):
        if max(255 - v for v in a) > 30:
            assert all(abs(x - y) <= 3 for x, y in zip(a, b))
