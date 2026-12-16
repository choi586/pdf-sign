"""서명 목록 팝업 (맥 미리보기 방식)."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QPushButton,
    QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from .qtutil import png_to_qpixmap
from .store import SavedSignature, SignatureStore
from .views import SCROLLBAR_STYLE

THUMB = QSize(170, 54)
MIN_LIST_HEIGHT = 120
MAX_NAME_WIDTH = 180  # 이보다 긴 이름은 … 로 줄인다
SCROLLBAR_WIDTH = 16
SCREEN_MARGIN = 12  # 목록과 화면 끝 사이 여백


def _thumb(png: bytes) -> QPixmap:
    pm = png_to_qpixmap(png)
    canvas = QPixmap(THUMB)
    canvas.fill(Qt.GlobalColor.white)
    if not pm.isNull():
        from PySide6.QtGui import QPainter
        scaled = pm.scaled(THUMB - QSize(8, 8), Qt.AspectRatioMode.KeepAspectRatio,
                           Qt.TransformationMode.SmoothTransformation)
        p = QPainter(canvas)
        p.drawPixmap((THUMB.width() - scaled.width()) // 2,
                     (THUMB.height() - scaled.height()) // 2, scaled)
        p.end()
    return canvas


class SignatureListPopup(QFrame):
    chosen = Signal(int)            # 서명을 눌러 삽입 대기
    deleted = Signal(object)        # 지운 SavedSignature (삭제 취소용)
    newFromImage = Signal()
    newFromSelection = Signal()
    newByDrawing = Signal()

    def __init__(self, store: SignatureStore, parent=None):
        super().__init__(parent, Qt.WindowType.Popup)
        self.store = store
        self.setObjectName("sigPopup")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(380)

        self.search = QLineEdit()
        self.search.setPlaceholderText("이름으로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.refresh())
        self.sort = QComboBox()
        self.sort.addItems(["최근 사용순", "이름순"])
        self.sort.currentIndexChanged.connect(lambda _i: self.refresh())
        top = QHBoxLayout()
        top.addWidget(self.search, 1)
        top.addWidget(self.sort)

        self._rows_host = QWidget()
        self._rows = QVBoxLayout(self._rows_host)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(4)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._rows_host)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(SCROLLBAR_STYLE)  # 맥에서도 스크롤 막대가 계속 보이게
        scroll.setFixedHeight(MIN_LIST_HEIGHT)

        self.new_btn = QPushButton("＋ 새 서명 만들기")
        menu = QMenu(self.new_btn)
        menu.addAction("이미지에서 가져오기", self._emit_close(self.newFromImage))
        self.act_selection = menu.addAction("현재 선택한 서명 저장", self._emit_close(self.newFromSelection))
        menu.addAction("직접 서명", self._emit_close(self.newByDrawing))
        self.new_btn.setMenu(menu)

        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(scroll, 1)
        lay.addWidget(self.new_btn)

    def _emit_close(self, signal):
        def run() -> None:
            self.close()
            signal.emit()
        return run

    def show_under(self, anchor: QWidget, has_selection: bool) -> None:
        self.act_selection.setEnabled(has_selection)
        self.search.clear()
        self.refresh()
        self._place(anchor)
        self.scroll.verticalScrollBar().setValue(0)
        self.show()
        self.search.setFocus()

    def _place(self, anchor: QWidget) -> None:
        """서명 수에 맞춰 목록을 늘린다. 화면 아래 끝을 넘으면 거기까지만 늘리고 나머지는 스크롤."""
        pos = anchor.mapToGlobal(anchor.rect().bottomLeft())
        area = anchor.screen().availableGeometry()
        bottom = area.bottom() - SCREEN_MARGIN
        rows = max(MIN_LIST_HEIGHT, self._rows.sizeHint().height())
        # 이름·삭제 버튼이 스크롤 막대에 가려 잘리지 않을 폭
        self.scroll.setMinimumWidth(self._rows.sizeHint().width() + SCROLLBAR_WIDTH)
        self.scroll.setFixedHeight(MIN_LIST_HEIGHT)
        self.adjustSize()
        chrome = self.height() - MIN_LIST_HEIGHT  # 찾기 칸과 아래 버튼이 차지하는 높이
        # 창이 화면 아래쪽에 있어도 화면 절반 높이는 쓸 수 있게 위로 올린다.
        room = max(bottom - pos.y(), area.height() // 2)
        self.scroll.setFixedHeight(max(MIN_LIST_HEIGHT, min(rows, room - chrome)))
        self.adjustSize()
        # adjustSize 는 화면 높이의 2/3 에서 멈추므로 직접 맞춘다.
        self.resize(self.width(), chrome + self.scroll.height())
        x = max(area.left(), min(pos.x(), area.right() - self.width()))
        self.move(x, max(area.top(), min(pos.y(), bottom - self.height())))

    def refresh(self) -> None:
        while self._rows.count():
            w = self._rows.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        items = self.store.list(self.search.text().strip(), by_name=self.sort.currentIndex() == 1)
        if not items:
            empty = QLabel("저장된 서명이 없습니다." if not self.search.text().strip()
                           else "찾는 이름의 서명이 없습니다.")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color:#6b7684; padding:18px;")
            self._rows.addWidget(empty)
        for s in items:
            self._rows.addWidget(self._row(s))
        self._rows.addStretch(1)

    def _row(self, s: SavedSignature) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        pick = QToolButton()
        pick.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        pick.setIcon(QIcon(_thumb(s.png)))
        pick.setIconSize(THUMB)
        pick.setText(pick.fontMetrics().elidedText(s.name, Qt.TextElideMode.ElideRight, MAX_NAME_WIDTH))
        pick.setToolTip(f"{s.name}\n눌러서 PDF에 넣기")
        pick.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        pick.setObjectName("sigPick")
        pick.clicked.connect(lambda _c=False, i=s.id: self._choose(i))
        rename = QToolButton()
        rename.setText("이름")
        rename.setToolTip("이름 바꾸기")
        rename.clicked.connect(lambda _c=False, sig=s: self._rename(sig))
        delete = QToolButton()
        delete.setText("×")
        delete.setToolTip("목록에서 삭제")
        delete.setObjectName("sigDelete")
        delete.clicked.connect(lambda _c=False, sig=s: self._delete(sig))
        h.addWidget(pick, 1)
        h.addWidget(rename)
        h.addWidget(delete)
        return row

    def _choose(self, sig_id: int) -> None:
        self.close()
        self.chosen.emit(sig_id)

    def _rename(self, s: SavedSignature) -> None:
        name, ok = QInputDialog.getText(self, "이름 바꾸기", "서명 이름", text=s.name)
        if ok and name.strip():
            self.store.rename(s.id, name.strip())
        self.show()
        self.refresh()

    def _delete(self, s: SavedSignature) -> None:
        self.store.delete(s.id)  # 확인창 없이 바로 삭제
        self.refresh()
        self.deleted.emit(s)
