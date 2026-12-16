"""메인 창."""
from __future__ import annotations

import os

from PIL import Image
from PySide6.QtCore import QSettings, QSize, QStandardPaths, Qt, QTimer
from PySide6.QtGui import (
    QAction, QColor, QFont, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMenu, QMessageBox, QPushButton, QSpinBox, QSplitter, QToolBar, QToolButton, QVBoxLayout,
    QWidget,
)

from . import APP_NAME, __version__
from .coords import CSS_PX_TO_PT, trimmed_screen_size
from .draw_dialog import DrawDialog
from .imaging import IMAGE_EXTS, load_image, remove_white_background, to_png_bytes, trim
from .pdfdoc import PdfError, TargetPdf, hide_unsigned_fields, open_pdf_bytes
from .qtutil import pil_to_qpixmap, png_to_qpixmap, qimage_to_pil
from .sig_list import SignatureListPopup
from .source_view import SourceView
from .store import SavedSignature, SignatureStore
from .target_view import Pending, TargetView

IMAGE_FILTER = "이미지 및 PDF (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp *.pdf)"
ONLY_IMAGE_FILTER = "이미지 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)"
PDF_FILTER = "PDF 문서 (*.pdf)"
PDF_100 = 96.0 / 72.0  # PDF 100% 일 때 1포인트당 논리 픽셀

STYLE = """
QMainWindow, QWidget { font-size: 14px; }
QToolBar { spacing: 6px; padding: 6px; background: #f6f8fa; border-bottom: 1px solid #d8dee4; }
QToolBar QToolButton { padding: 6px 12px; border-radius: 6px; }
QToolBar QToolButton:hover { background: #e4e9ef; }
QToolBar QToolButton#save { background: #1a73e8; color: white; font-weight: 600; }
QToolBar QToolButton#save:hover { background: #1765cc; }
QToolBar QToolButton#save:disabled { background: #9fc0ee; color: #eef4fd; }
QPushButton, QToolButton { padding: 5px 10px; }
QPushButton#primary { background: #1a73e8; color: white; border: none; border-radius: 6px; padding: 7px 18px; }
QPushButton#primary:disabled { background: #9fc0ee; }
QLabel#paneTitle { font-weight: 700; font-size: 15px; }
QLabel#paneFile { color: #57606a; }
QFrame#paneHeaderLeft { background: #eef6ee; border-bottom: 1px solid #d8dee4; }
QFrame#paneHeaderRight { background: #eaf2fd; border-bottom: 1px solid #d8dee4; }
QFrame#strip { background: #f6f8fa; border-top: 1px solid #d8dee4; }
QToolButton#sigPick { text-align: left; padding: 4px; border: 1px solid #d8dee4; border-radius: 6px; background: white; }
QToolButton#sigPick:hover { border-color: #1a73e8; }
QToolButton#sigDelete { font-size: 18px; color: #b3261e; }
QFrame#sigPopup { background: #ffffff; border: 1px solid #b8bec6; }
QStatusBar { font-size: 14px; }
"""


def glyph_icon(glyph: str, color: str = "#24292f") -> QIcon:
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    f = QFont()
    f.setPixelSize(34)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    return QIcon(pm)


def data_dir() -> str:
    override = os.environ.get("PDFSIGN_DATA_DIR")
    if override:
        return override
    return QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setStyleSheet(STYLE)
        self.resize(1280, 820)
        self.settings = QSettings()
        self.store = SignatureStore(os.path.join(data_dir(), "signatures.db"))

        # 왼쪽에서 방금 뽑은 서명 (가공 전 원본과 화면 크기)
        self._raw: Image.Image | None = None
        self._raw_screen: tuple[float, float] = (0.0, 0.0)
        self._current: Pending | None = None  # 가공을 마친 현재 선택 서명
        self._deleted: SavedSignature | None = None

        self.source = SourceView()
        self.target = TargetView()
        self._build_toolbar()
        self._build_panes()
        self._build_status()
        self._connect()
        self._restore()
        self._sync_all()
        self.set_status(self._idle_hint())

    # ======================================================================
    # 화면 구성
    # ======================================================================
    def _build_toolbar(self) -> None:
        tb = QToolBar("도구 모음", self)
        tb.setMovable(False)
        tb.setIconSize(QSize(22, 22))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(tb)
        self.toolbar = tb

        def act(text, glyph, slot, shortcut=None, tip=None):
            a = QAction(glyph_icon(glyph), text, self)
            a.triggered.connect(lambda _c=False: slot())
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setToolTip(tip or text)
            tb.addAction(a)
            return a

        self.act_open = act("PDF 열기", "📂", self.choose_target, "Ctrl+O", "서명할 PDF 열기 (Ctrl+O)")
        self.act_list = act("서명 목록", "☰", self.show_signature_list, None, "저장해 둔 서명 꺼내기")
        self.act_draw = act("직접 서명", "✎", self.draw_signature, None, "마우스·손가락·펜으로 서명하기")
        self.act_reuse = act("마지막 서명 다시 사용", "⟳", self.reuse_last, None, "방금 넣은 서명을 한 번 더 넣기")
        tb.addSeparator()
        self.act_undo = act("실행 취소", "↶", self.target.undo, "Ctrl+Z", "실행 취소 (Ctrl+Z)")
        self.act_redo = act("다시 실행", "↷", self.target.redo, "Ctrl+Y", "다시 실행 (Ctrl+Y)")
        tb.addSeparator()
        self.act_save = act("저장", "💾", self.save, "Ctrl+S", "기존 PDF 파일에 저장 (Ctrl+S)")
        tb.widgetForAction(self.act_save).setObjectName("save")

        spacer = QWidget()
        spacer.setSizePolicy(spacer.sizePolicy().Policy.Expanding, spacer.sizePolicy().Policy.Preferred)
        tb.addWidget(spacer)
        more = QToolButton()
        more.setText("더보기")
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(more)
        self.act_save_as = menu.addAction("다른 이름으로 저장…", self.save_as)
        self.act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.addAction(self.act_save_as)
        menu.addSeparator()
        menu.addAction("프로그램 정보", self.about)
        more.setMenu(menu)
        tb.addWidget(more)

    def _pane_header(self, title: str, obj_name: str, on_close):
        frame = QFrame()
        frame.setObjectName(obj_name)
        h = QHBoxLayout(frame)
        h.setContentsMargins(10, 6, 6, 6)
        t = QLabel(title)
        t.setObjectName("paneTitle")
        name = QLabel("")
        name.setObjectName("paneFile")
        name.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        close = QToolButton()
        close.setText("×")
        close.setToolTip("닫기")
        close.clicked.connect(lambda _c=False: on_close())
        h.addWidget(t)
        h.addWidget(name, 1)
        h.addWidget(close)
        return frame, name, close

    @staticmethod
    def _btn(text: str, slot, tip: str | None = None) -> QPushButton:
        b = QPushButton(text)
        b.clicked.connect(lambda _c=False: slot())
        if tip:
            b.setToolTip(tip)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return b

    def _build_panes(self) -> None:
        # ---- 왼쪽 ----
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        header, self.src_name, self.src_close = self._pane_header(
            "① 서명 가져오기", "paneHeaderLeft", self.close_source)
        lv.addWidget(header)

        row1 = QHBoxLayout()
        row1.setContentsMargins(8, 6, 8, 2)
        row1.addWidget(self._btn("이미지·PDF 열기", self.choose_source))
        self.btn_full = self._btn("전체 이미지 사용", self.source.select_all,
                                  "보이는 그림 전체를 서명으로 사용")
        self.btn_rotate = self._btn("회전", self.source.rotate_image, "이미지를 90도 돌리기")
        self.chk_bg = QCheckBox("흰색 배경 없애기")
        self.chk_bg.setChecked(True)
        self.chk_bg.setToolTip("종이 배경을 투명하게 해서 문서의 글씨와 표를 가리지 않게 합니다")
        row1.addWidget(self.btn_full)
        row1.addWidget(self.btn_rotate)
        row1.addWidget(self.chk_bg)
        row1.addStretch(1)
        lv.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setContentsMargins(8, 2, 8, 6)
        self.src_zoom_out = self._btn("－", self.source.zoom_out, "축소")
        self.src_zoom_label = QLabel("100%")
        self.src_zoom_label.setMinimumWidth(48)
        self.src_zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.src_zoom_in = self._btn("＋", self.source.zoom_in, "확대")
        self.src_fit = self._btn("화면 맞춤", self.source.fit_page)
        self.src_prev = self._btn("◀", lambda: self.source.set_page(self.source.page_index - 1), "이전 페이지")
        self.src_page = QSpinBox()
        self.src_page.setMinimum(1)
        self.src_page.setKeyboardTracking(False)
        self.src_total = QLabel("/ 1")
        self.src_next = self._btn("▶", lambda: self.source.set_page(self.source.page_index + 1), "다음 페이지")
        for w in (self.src_zoom_out, self.src_zoom_label, self.src_zoom_in, self.src_fit):
            row2.addWidget(w)
        row2.addStretch(1)
        for w in (self.src_prev, self.src_page, self.src_total, self.src_next):
            row2.addWidget(w)
        lv.addLayout(row2)
        lv.addWidget(self.source, 1)

        strip = QFrame()
        strip.setObjectName("strip")
        sh = QHBoxLayout(strip)
        sh.setContentsMargins(8, 6, 8, 6)
        sh.addWidget(QLabel("선택한 서명"))
        self.sel_preview = QLabel()
        self.sel_preview.setFixedSize(150, 48)
        self.sel_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sel_preview.setStyleSheet("background:white; border:1px solid #d8dee4;")
        sh.addWidget(self.sel_preview)
        self.btn_save_sig = self._btn("서명 목록에 저장", self.save_current_signature,
                                      "자주 쓰는 서명이면 이름을 붙여 저장")
        sh.addWidget(self.btn_save_sig)
        sh.addStretch(1)
        lv.addWidget(strip)

        # ---- 오른쪽 ----
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        header, self.tgt_name, self.tgt_close = self._pane_header(
            "② 서명할 문서", "paneHeaderRight", self.close_target)
        rv.addWidget(header)
        row = QHBoxLayout()
        row.setContentsMargins(8, 6, 8, 6)
        self.tgt_prev = self._btn("◀", lambda: self.target.goto_page(self.target.current_page - 1), "이전 페이지")
        self.tgt_page = QSpinBox()
        self.tgt_page.setMinimum(1)
        self.tgt_page.setKeyboardTracking(False)
        self.tgt_total = QLabel("/ 1")
        self.tgt_next = self._btn("▶", lambda: self.target.goto_page(self.target.current_page + 1), "다음 페이지")
        self.tgt_zoom_out = self._btn("－", self.target.zoom_out, "축소")
        self.tgt_zoom_label = QLabel("100%")
        self.tgt_zoom_label.setMinimumWidth(48)
        self.tgt_zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.tgt_zoom_in = self._btn("＋", self.target.zoom_in, "확대")
        self.tgt_fit_page = self._btn("페이지 맞춤", self.target.fit_page)
        self.tgt_fit_width = self._btn("너비 맞춤", self.target.fit_width)
        for w in (self.tgt_prev, self.tgt_page, self.tgt_total, self.tgt_next):
            row.addWidget(w)
        row.addStretch(1)
        for w in (self.tgt_zoom_out, self.tgt_zoom_label, self.tgt_zoom_in,
                  self.tgt_fit_page, self.tgt_fit_width):
            row.addWidget(w)
        rv.addLayout(row)
        rv.addWidget(self.target, 1)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(left)
        self.splitter.addWidget(right)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(6)
        self.splitter.setStretchFactor(0, 2)  # 기본 40:60
        self.splitter.setStretchFactor(1, 3)
        self._default_split = True
        self.setCentralWidget(self.splitter)

    def _build_status(self) -> None:
        sb = self.statusBar()
        self.status_label = QLabel("")
        sb.addWidget(self.status_label, 1)
        self.undo_delete_btn = QPushButton("삭제 취소")
        self.undo_delete_btn.clicked.connect(lambda _c=False: self.undo_delete())
        self.undo_delete_btn.setVisible(False)
        sb.addPermanentWidget(self.undo_delete_btn)
        self.dirty_label = QLabel("")
        self.dirty_label.setStyleSheet("color:#b3261e; font-weight:600; padding-right:8px;")
        sb.addPermanentWidget(self.dirty_label)
        self._undo_delete_timer = QTimer(self)
        self._undo_delete_timer.setSingleShot(True)
        self._undo_delete_timer.timeout.connect(self._forget_deleted)

    def _connect(self) -> None:
        s, t = self.source, self.target
        s.filesDropped.connect(self.on_source_drop)
        s.emptyClicked.connect(self.choose_source)
        s.selectionMade.connect(self.on_selection)
        s.selectionCleared.connect(self.on_selection_cleared)
        s.contentChanged.connect(self._sync_all)
        s.pageChanged.connect(lambda _i: self._sync_source())
        s.zoomChanged.connect(lambda _z: self._sync_source())
        self.src_page.valueChanged.connect(lambda v: s.set_page(v - 1))
        self.chk_bg.toggled.connect(lambda _on: self._reprocess())

        t.filesDropped.connect(self.on_target_drop)
        t.emptyClicked.connect(self.choose_target)
        t.documentChanged.connect(self._sync_all)
        t.pageChanged.connect(lambda _i: self._sync_target())
        t.zoomChanged.connect(lambda _z: self._sync_target())
        t.undoStateChanged.connect(self._sync_actions)
        t.modifiedChanged.connect(self._on_modified)
        t.pendingChanged.connect(self._sync_actions)
        t.placed.connect(lambda: self.set_status("서명을 삽입했습니다. 끌어서 옮기거나 모서리를 끌어 크기를 바꿀 수 있습니다."))
        t.message.connect(self.set_status)
        self.tgt_page.valueChanged.connect(lambda v: t.goto_page(v - 1))

        paste = QShortcut(QKeySequence.StandardKey.Paste, self)
        paste.activated.connect(self.paste_image)
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        esc.activated.connect(self.cancel_pending)

        self.popup = SignatureListPopup(self.store, self)
        self.popup.chosen.connect(self.use_saved_signature)
        self.popup.deleted.connect(self.on_signature_deleted)
        self.popup.newFromImage.connect(self.new_signature_from_image)
        self.popup.newFromSelection.connect(self.save_current_signature)
        self.popup.newByDrawing.connect(self.draw_signature)

    def _restore(self) -> None:
        geo = self.settings.value("window/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        sp = self.settings.value("window/splitter")
        if sp is not None:
            self.splitter.restoreState(sp)
            self._default_split = False
        self.chk_bg.setChecked(self.settings.value("source/remove_background", True, type=bool))

    # ======================================================================
    # 상태 표시
    # ======================================================================
    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _idle_hint(self) -> str:
        if self.target.pending is not None:
            if self.target.pdf is None:
                return "서명을 선택했습니다. 오른쪽에 서명할 PDF를 열어주세요."
            return "오른쪽 PDF에서 삽입할 위치를 클릭하세요."
        if self.target.pdf is None:
            return "PDF를 열어주세요."
        if self.source.is_empty():
            return "왼쪽에 서명이 있는 이미지나 PDF를 열거나, 서명 목록·직접 서명을 사용하세요."
        return "서명 영역을 드래그하세요."

    def _on_modified(self, modified: bool) -> None:
        self.dirty_label.setText("● 저장하지 않은 변경 사항이 있습니다" if modified else "")
        self._sync_actions()

    def _sync_all(self) -> None:
        self._sync_source()
        self._sync_target()
        self._sync_actions()

    def _sync_source(self) -> None:
        s = self.source
        has = not s.is_empty()
        self.src_name.setText(s.name)
        self.src_close.setVisible(has)
        for w in (self.btn_full, self.src_zoom_out, self.src_zoom_in, self.src_fit):
            w.setEnabled(has)
        self.btn_rotate.setEnabled(s.kind == "image")
        self.btn_full.setText("전체 페이지 사용" if s.kind == "pdf" else "전체 이미지 사용")
        is_pdf = s.kind == "pdf"
        for w in (self.src_prev, self.src_page, self.src_total, self.src_next):
            w.setVisible(is_pdf)
        if is_pdf:
            self.src_page.blockSignals(True)
            self.src_page.setMaximum(s.page_count)
            self.src_page.setValue(s.page_index + 1)
            self.src_page.blockSignals(False)
            self.src_total.setText(f"/ {s.page_count}")
            self.src_prev.setEnabled(s.page_index > 0)
            self.src_next.setEnabled(s.page_index < s.page_count - 1)
        pct = s.zoom / PDF_100 if is_pdf else s.zoom
        self.src_zoom_label.setText(f"{round(pct * 100)}%" if has else "")

    def _sync_target(self) -> None:
        t = self.target
        has = t.pdf is not None
        self.tgt_name.setText(os.path.basename(t.pdf.path) if has else "")
        self.tgt_name.setToolTip(t.pdf.path if has else "")
        self.tgt_close.setVisible(has)
        for w in (self.tgt_prev, self.tgt_page, self.tgt_next, self.tgt_zoom_out, self.tgt_zoom_in,
                  self.tgt_fit_page, self.tgt_fit_width):
            w.setEnabled(has)
        self.tgt_page.blockSignals(True)
        self.tgt_page.setMaximum(max(t.page_count, 1))
        self.tgt_page.setValue(t.current_page + 1)
        self.tgt_page.blockSignals(False)
        self.tgt_total.setText(f"/ {max(t.page_count, 1)}")
        if has:
            self.tgt_prev.setEnabled(t.current_page > 0)
            self.tgt_next.setEnabled(t.current_page < t.page_count - 1)
        self.tgt_zoom_label.setText(f"{round(t.zoom / PDF_100 * 100)}%" if has else "")
        title = APP_NAME
        if has:
            title = f"{os.path.basename(t.pdf.path)} — {APP_NAME}"
        self.setWindowTitle(title)

    def _sync_actions(self) -> None:
        t = self.target
        has = t.pdf is not None
        self.act_undo.setEnabled(t.can_undo())
        self.act_redo.setEnabled(t.can_redo())
        self.act_save.setEnabled(has and t.is_modified())
        self.act_save_as.setEnabled(has)
        self.act_reuse.setEnabled(t.last_used is not None)
        self.btn_save_sig.setEnabled(self._current is not None)
        if self._current is not None:
            pm = self._current.pixmap.scaled(
                self.sel_preview.size() - QSize(6, 6), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            self.sel_preview.setPixmap(pm)
        else:
            self.sel_preview.clear()

    # ======================================================================
    # 파일 열기
    # ======================================================================
    def _ask_password(self, name: str) -> str | None:
        text, ok = QInputDialog.getText(
            self, "암호 입력", f"{name}\n암호가 걸린 PDF입니다. 암호를 입력해 주세요.",
            QLineEdit.EchoMode.Password)
        return text if ok and text else None

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, APP_NAME, text)

    def _last_dir(self) -> str:
        return self.settings.value("last_dir", "", type=str)

    def _remember_dir(self, path: str) -> None:
        self.settings.setValue("last_dir", os.path.dirname(path))

    # ---- 오른쪽 대상 PDF ----
    def choose_target(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "서명할 PDF 열기", self._last_dir(), PDF_FILTER)
        if path:
            self.open_target(path)

    def open_target(self, path: str) -> bool:
        if not self.confirm_discard():
            return False
        password = None
        while True:
            try:
                pdf = TargetPdf.open(path, password)
                break
            except PdfError as e:
                if e.kind == "password":
                    if password is not None:
                        self._warn(e.message)
                    password = self._ask_password(os.path.basename(path))
                    if password is None:
                        return False
                    continue
                self._warn(e.message)
                return False
        self._remember_dir(path)
        self.target.set_document(pdf)
        if pdf.has_certificate_signature:
            QMessageBox.information(
                self, APP_NAME,
                "이 PDF에는 인증서 기반 디지털 서명이 들어 있습니다.\n"
                "서명 이미지를 넣어 저장하면 기존 디지털 서명의 유효성이 달라질 수 있습니다.")
        self.set_status(self._idle_hint())
        return True

    def close_target(self) -> None:
        if self.target.pdf is None or not self.confirm_discard():
            return
        self.target.set_document(None)
        self.set_status(self._idle_hint())

    def on_target_drop(self, files: list[str]) -> None:
        for f in files:
            if f.lower().endswith(".pdf"):
                self.open_target(f)
                return
        for f in files:
            if os.path.splitext(f)[1].lower() in IMAGE_EXTS:
                if self.open_source(f):
                    self.set_status("이미지는 왼쪽 ‘서명 가져오기’에서 열었습니다. 서명 영역을 드래그하세요.")
                return
        self.set_status("오른쪽에는 PDF 파일만 열 수 있습니다.")

    # ---- 왼쪽 서명 원본 ----
    def choose_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "서명이 있는 이미지 또는 PDF 열기",
                                              self._last_dir(), IMAGE_FILTER)
        if path:
            self.open_source(path)

    def open_source(self, path: str) -> bool:
        ext = os.path.splitext(path)[1].lower()
        name = os.path.basename(path)
        if ext == ".pdf":
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                self._warn("PDF를 읽을 수 없습니다.")
                return False
            password = None
            while True:
                try:
                    doc = open_pdf_bytes(data, password)
                    break
                except PdfError as e:
                    if e.kind == "password":
                        if password is not None:
                            self._warn(e.message)
                        password = self._ask_password(name)
                        if password is None:
                            return False
                        continue
                    self._warn(e.message)
                    return False
            self._clear_current()
            hide_unsigned_fields(doc)
            self.source.load_pdf(doc, name)
        elif ext in IMAGE_EXTS:
            try:
                img = load_image(path)
            except Exception:
                self._warn("이미지를 열 수 없습니다.")
                return False
            self._clear_current()
            self.source.load_image(img, name)
        else:
            self.set_status("이미지(JPG, PNG 등)나 PDF 파일만 열 수 있습니다. 한글·워드 문서는 화면을 캡처해 Ctrl+V로 붙여넣으세요.")
            return False
        self._remember_dir(path)
        self.set_status("서명 영역을 드래그하세요.")
        return True

    def close_source(self) -> None:
        self._clear_current()
        self.source.clear()
        self.set_status(self._idle_hint())

    def on_source_drop(self, files: list[str]) -> None:
        for f in files:
            if self.source.accepts_file(f):
                self.open_source(f)
                return
        self.set_status("이미지(JPG, PNG 등)나 PDF 파일만 열 수 있습니다.")

    def paste_image(self) -> None:
        cb = QGuiApplication.clipboard()
        md = cb.mimeData()
        if md is not None and md.hasImage():
            qimg = cb.image()
            if not qimg.isNull():
                self._clear_current()
                self.source.load_image(qimage_to_pil(qimg), "붙여넣은 이미지")
                self.set_status("서명 영역을 드래그하세요.")
                return
        if md is not None and md.hasUrls():
            for u in md.urls():
                if u.isLocalFile() and self.source.accepts_file(u.toLocalFile()):
                    self.open_source(u.toLocalFile())
                    return
        self.set_status("클립보드에 이미지가 없습니다. Win+Shift+S로 화면을 캡처한 뒤 Ctrl+V를 눌러 주세요.")

    # ======================================================================
    # 서명 선택 → 삽입 대기
    # ======================================================================
    def _clear_current(self) -> None:
        self._raw = None
        self._current = None
        self._sync_actions()

    def on_selection(self) -> None:
        out = self.source.extract()
        if out is None:
            return
        self._raw, w, h = out
        self._raw_screen = (w, h)
        self._reprocess()

    def on_selection_cleared(self) -> None:
        self._clear_current()

    def _reprocess(self) -> None:
        """현재 선택을 (배경 제거 설정에 맞춰) 가공해 삽입 대기 상태로 만든다."""
        self.settings.setValue("source/remove_background", self.chk_bg.isChecked())
        if self._raw is None:
            return
        img = self._raw
        w, h = self._raw_screen
        note = ""
        if self.chk_bg.isChecked():
            cleared = remove_white_background(img)
            trimmed, box = trim(cleared)
            if box == (0, 0, cleared.width, cleared.height) and cleared.getchannel("A").getbbox() is None:
                note = " (서명 획을 찾지 못해 배경을 그대로 두었습니다)"
            else:
                # 빈 여백만큼만 크기를 줄인다. 획의 보이는 크기는 그대로다.
                w, h = trimmed_screen_size(w, h, cleared.size, box)
                img = trimmed
        pending = Pending(to_png_bytes(img), pil_to_qpixmap(img), screen_size=(w, h))
        self._current = pending
        self.target.set_pending(pending)
        self._sync_actions()
        self.set_status(self._idle_hint() + note)

    def cancel_pending(self) -> None:
        if self.target.cancel_pending():
            self.set_status("삽입을 취소했습니다. " + self._idle_hint())

    def reuse_last(self) -> None:
        if self.target.reuse_last():
            self.set_status(self._idle_hint())

    # ======================================================================
    # 서명 목록 · 직접 서명
    # ======================================================================
    def _px_per_pt(self) -> float:
        return self.target.zoom if self.target.pdf is not None else 1.0 / CSS_PX_TO_PT

    def show_signature_list(self) -> None:
        anchor = self.toolbar.widgetForAction(self.act_list)
        self.popup.show_under(anchor, self._current is not None)

    def use_saved_signature(self, sig_id: int) -> None:
        s = self.store.get(sig_id)
        if s is None:
            return
        self.store.touch(sig_id)
        pending = Pending(s.png, png_to_qpixmap(s.png),
                          point_size=(s.width_pt, s.height_pt), label=s.name)
        self.target.set_pending(pending)
        self.set_status(self._idle_hint())

    def save_current_signature(self) -> None:
        if self._current is None:
            self.set_status("먼저 왼쪽에서 서명 영역을 드래그하세요.")
            return
        name, ok = QInputDialog.getText(self, "서명 목록에 저장", "이 서명의 이름 (예: 홍길동)")
        name = name.strip()
        if not ok or not name:
            return
        w, h = self._current.size_pt(self._px_per_pt())
        self.store.add(name, self._current.png, w, h)
        self.set_status(f"‘{name}’ 서명을 목록에 저장했습니다.")

    def new_signature_from_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "서명 이미지 선택", self._last_dir(), ONLY_IMAGE_FILTER)
        if not path:
            return
        try:
            img = load_image(path)
        except Exception:
            self._warn("이미지를 열 수 없습니다.")
            return
        cleared = remove_white_background(img)
        if cleared.getchannel("A").getbbox() is not None:
            img, _box = trim(cleared)
        default = os.path.splitext(os.path.basename(path))[0]
        name, ok = QInputDialog.getText(self, "서명 목록에 저장", "이 서명의 이름", text=default)
        name = name.strip()
        if not ok or not name:
            return
        k = min(130.0 / img.width, 45.0 / img.height)
        self.store.add(name, to_png_bytes(img), img.width * k, img.height * k)
        self.set_status(f"‘{name}’ 서명을 목록에 저장했습니다.")
        self.show_signature_list()

    def draw_signature(self) -> None:
        dlg = DrawDialog(self)
        dlg.setStyleSheet(STYLE)
        if dlg.exec() != DrawDialog.DialogCode.Accepted or dlg.result_image is None:
            return
        img = dlg.result_image
        sw, sh = dlg.result_screen
        # 입력 칸은 크게 그리도록 넓으므로, 문서에는 보통 서명 크기로 줄여 넣는다
        k = min(150.0 / sw, 40.0 / sh, CSS_PX_TO_PT)
        size = (sw * k, sh * k)
        png = to_png_bytes(img)
        name, note = "", ""
        if dlg.save_name is not None:
            name = dlg.save_name or self._next_drawn_name()
            self.store.add(name, png, size[0], size[1])
            note = f"‘{name}’ 서명을 목록에 저장했습니다. "
        self.target.set_pending(Pending(png, pil_to_qpixmap(img), point_size=size,
                                        label=name))
        self.set_status(note + self._idle_hint())

    def _next_drawn_name(self) -> str:
        used = {s.name for s in self.store.list()}
        n = 1
        while f"직접 서명 {n}" in used:
            n += 1
        return f"직접 서명 {n}"

    def on_signature_deleted(self, sig: SavedSignature) -> None:
        self._deleted = sig
        self.undo_delete_btn.setVisible(True)
        self._undo_delete_timer.start(8000)
        self.set_status(f"‘{sig.name}’ 서명을 목록에서 삭제했습니다.")

    def undo_delete(self) -> None:
        if self._deleted is None:
            return
        self.store.restore(self._deleted)
        self.set_status(f"‘{self._deleted.name}’ 서명을 되살렸습니다.")
        self._forget_deleted()
        if self.popup.isVisible():
            self.popup.refresh()

    def _forget_deleted(self) -> None:
        self._deleted = None
        self._undo_delete_timer.stop()
        self.undo_delete_btn.setVisible(False)

    # ======================================================================
    # 저장
    # ======================================================================
    def save(self) -> bool:
        t = self.target
        if t.pdf is None:
            return False
        if not t.is_modified():
            self.set_status("변경 사항이 없습니다.")
            return True
        try:
            t.pdf.save(t.placements())
        except PdfError as e:
            box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, e.message, parent=self)
            retry = box.addButton("다시 시도", QMessageBox.ButtonRole.AcceptRole)
            other = box.addButton("다른 이름으로 저장", QMessageBox.ButtonRole.ActionRole)
            box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is retry:
                return self.save()
            if box.clickedButton() is other:
                return self.save_as()
            return False
        t.mark_saved()
        self.set_status("기존 PDF 파일에 서명이 저장되었습니다.")
        return True

    def save_as(self) -> bool:
        t = self.target
        if t.pdf is None:
            return False
        path, _ = QFileDialog.getSaveFileName(self, "다른 이름으로 저장", t.pdf.path, PDF_FILTER)
        if not path:
            return False
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            t.pdf.save(t.placements(), dest=path)
        except PdfError as e:
            self._warn(e.message)
            return False
        t.pdf.rebind(path)
        t.mark_saved()
        self._sync_target()
        self.set_status("저장이 완료되었습니다.")
        return True

    def confirm_discard(self) -> bool:
        """저장하지 않은 변경이 있으면 물어본다. 계속해도 되면 True."""
        if self.target.pdf is None or not self.target.is_modified():
            return True
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME,
                          "저장하지 않은 변경 사항이 있습니다.", parent=self)
        save = box.addButton("저장하고 계속하기", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("저장하지 않고 계속하기", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("취소", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is save:
            return self.save()
        return box.clickedButton() is discard

    def about(self) -> None:
        QMessageBox.about(
            self, "프로그램 정보",
            f"{APP_NAME} {__version__}\n\n"
            "PDF에 서명 이미지를 넣는 도구입니다.\n"
            "인증서 기반 전자서명이 아니며, 본인 확인을 대신하지 않습니다.\n"
            "서명 당사자의 동의를 받은 서명만 사용하세요.\n\n"
            "모든 작업은 이 컴퓨터 안에서만 처리됩니다.")

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self._default_split:
            self._default_split = False
            total = max(self.splitter.width(), 100)
            self.splitter.setSizes([round(total * 0.4), total - round(total * 0.4)])

    def closeEvent(self, e) -> None:
        if not self.confirm_discard():
            e.ignore()
            return
        self.settings.setValue("window/geometry", self.saveGeometry())
        self.settings.setValue("window/splitter", self.splitter.saveState())
        self.store.close()
        e.accept()
