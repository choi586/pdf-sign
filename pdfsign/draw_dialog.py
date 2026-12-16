"""직접 서명하기 (마우스·터치·펜)."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QRadioButton, QVBoxLayout, QWidget,
)

from .imaging import trim
from .qtutil import qimage_to_pil

COLORS = [("검정", "#111111"), ("파랑", "#1432b4"), ("빨강", "#c81e1e")]
WIDTHS = [("가늘게", 2.0), ("보통", 3.5), ("굵게", 5.5)]
RENDER_SCALE = 3  # 화면보다 선명하게 저장


class SignCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(QSize(640, 260))
        self.setAttribute(Qt.WidgetAttribute.WA_StaticContents, True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.strokes: list[tuple[QPainterPath, QColor, float]] = []
        self._current: QPainterPath | None = None
        self._last = QPointF()
        self.color = QColor(COLORS[0][1])
        self.pen_width = WIDTHS[1][1]
        self.on_change = lambda: None

    def is_blank(self) -> bool:
        return not self.strokes

    def undo(self) -> None:
        if self.strokes:
            self.strokes.pop()
            self.update()
            self.on_change()

    def clear(self) -> None:
        self.strokes.clear()
        self.update()
        self.on_change()

    # 터치·펜은 Qt가 마우스 이벤트로도 전달하므로 마우스 처리만으로 모두 받는다.
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = e.position()
        self._current = QPainterPath(p)
        self._current.lineTo(p + QPointF(0.01, 0.01))  # 점만 찍어도 보이게
        self._last = p
        self.strokes.append((self._current, QColor(self.color), self.pen_width))
        self.update()
        self.on_change()
        e.accept()

    def mouseMoveEvent(self, e) -> None:
        if self._current is None:
            return
        p = e.position()
        # 직전 점과의 중간점까지 곡선으로 이어 화면 표시만 부드럽게 한다(획 경로는 그대로)
        mid = (self._last + p) / 2
        self._current.quadTo(self._last, mid)
        self._last = p
        self.update()
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if self._current is not None:
            self._current.lineTo(e.position())
            self._current = None
            self.update()
        e.accept()

    def wheelEvent(self, e) -> None:
        e.accept()  # 서명 중 스크롤·확대 방지

    def _draw(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for path, color, width in self.strokes:
            pen = QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.drawPath(path)

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.white)
        p.setPen(QPen(QColor("#d5dae0"), 1, Qt.PenStyle.DashLine))
        y = int(self.height() * 0.72)
        p.drawLine(30, y, self.width() - 30, y)
        self._draw(p)
        p.end()

    def render_image(self) -> tuple[Image.Image, float, float] | None:
        """투명 배경 서명 이미지와, 화면에서 보이던 크기(논리 픽셀)를 돌려준다."""
        if self.is_blank():
            return None
        img = QImage(self.width() * RENDER_SCALE, self.height() * RENDER_SCALE,
                     QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.scale(RENDER_SCALE, RENDER_SCALE)
        self._draw(p)
        p.end()
        pil, box = trim(qimage_to_pil(img))
        if pil.width < 2 or pil.height < 2:
            return None
        return pil, (box[2] - box[0]) / RENDER_SCALE, (box[3] - box[1]) / RENDER_SCALE


class DrawDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("직접 서명")
        self.result_image: Image.Image | None = None
        self.result_screen: tuple[float, float] = (0, 0)
        self.save_name: str | None = None

        self.canvas = SignCanvas(self)
        self.canvas.on_change = self._sync

        tools = QHBoxLayout()
        tools.addWidget(QLabel("펜 색상"))
        self._color_group = QButtonGroup(self)
        for i, (label, value) in enumerate(COLORS):
            b = QRadioButton(label)
            b.setChecked(i == 0)
            b.toggled.connect(lambda on, v=value: on and self._set_color(v))
            self._color_group.addButton(b)
            tools.addWidget(b)
        tools.addSpacing(18)
        tools.addWidget(QLabel("굵기"))
        self._width_group = QButtonGroup(self)
        for i, (label, value) in enumerate(WIDTHS):
            b = QRadioButton(label)
            b.setChecked(i == 1)
            b.toggled.connect(lambda on, v=value: on and self._set_width(v))
            self._width_group.addButton(b)
            tools.addWidget(b)
        tools.addStretch(1)
        self.undo_btn = QPushButton("실행 취소")
        self.undo_btn.clicked.connect(self.canvas.undo)
        self.clear_btn = QPushButton("모두 지우기")
        self.clear_btn.clicked.connect(self.canvas.clear)
        tools.addWidget(self.undo_btn)
        tools.addWidget(self.clear_btn)

        save_row = QHBoxLayout()
        self.save_check = QCheckBox("서명 목록에 저장하기")
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("이름 (예: 홍길동)")
        self.name_edit.setEnabled(False)
        self.save_check.toggled.connect(self.name_edit.setEnabled)
        self.save_check.toggled.connect(lambda _on: self._sync())
        self.name_edit.textChanged.connect(lambda _t: self._sync())
        save_row.addWidget(self.save_check)
        save_row.addWidget(self.name_edit, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_btn = QPushButton("취소")
        self.cancel_btn.clicked.connect(self.reject)
        self.done_btn = QPushButton("완료")
        self.done_btn.setDefault(True)
        self.done_btn.setObjectName("primary")
        self.done_btn.clicked.connect(self._finish)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.done_btn)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("아래 흰 칸에 마우스, 손가락 또는 펜으로 서명하세요."))
        lay.addWidget(self.canvas, 1)
        lay.addLayout(tools)
        lay.addLayout(save_row)
        lay.addLayout(buttons)
        self._sync()

    def _set_color(self, value: str) -> None:
        self.canvas.color = QColor(value)

    def _set_width(self, value: float) -> None:
        self.canvas.pen_width = value

    def _sync(self) -> None:
        blank = self.canvas.is_blank()
        need_name = self.save_check.isChecked() and not self.name_edit.text().strip()
        self.done_btn.setEnabled(not blank and not need_name)
        self.undo_btn.setEnabled(not blank)
        self.clear_btn.setEnabled(not blank)

    def _finish(self) -> None:
        out = self.canvas.render_image()
        if out is None:
            return
        self.result_image, w, h = out
        self.result_screen = (w, h)
        self.save_name = self.name_edit.text().strip() if self.save_check.isChecked() else None
        self.accept()
