"""공통 뷰: 확대·축소, 끌어다 놓기, 빈 화면 안내, PDF 페이지 그리기."""
from __future__ import annotations

import os

import pymupdf
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView, QLabel

from .qtutil import render_page

MIN_ZOOM, MAX_ZOOM = 0.05, 16.0
# 스크롤바 모양을 직접 정하면, 쓰지 않을 때 숨는 맥 기본 스크롤바 대신 항상 보이는 바가 된다
SCROLLBAR_STYLE = """
QScrollBar:horizontal { height: 16px; background: #dde2e8; border: none; margin: 0; }
QScrollBar:vertical { width: 16px; background: #dde2e8; border: none; margin: 0; }
QScrollBar::handle { background: #8b95a1; border-radius: 5px; margin: 3px; }
QScrollBar::handle:horizontal { min-width: 40px; }
QScrollBar::handle:vertical { min-height: 40px; }
QScrollBar::handle:hover, QScrollBar::handle:pressed { background: #5f6b7a; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
"""
MAX_RENDER_SIDE = 6000  # 한 페이지를 그릴 때 최대 픽셀 변


class PageItem(QGraphicsItem):
    """PDF 한 페이지. 좌표 단위는 포인트이며, 보이는 배율에 맞춰 필요할 때 그린다."""

    def __init__(self, doc: pymupdf.Document, index: int, cache: "PageCache"):
        super().__init__()
        self.doc = doc
        self.index = index
        r = doc[index].rect
        self.w, self.h = r.width, r.height
        self._cache = cache
        self._img = None
        self._img_zoom = 0.0
        self.setZValue(0)

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.w, self.h)

    def drop_image(self) -> None:
        self._img = None
        self._img_zoom = 0.0

    def paint(self, painter: QPainter, option, widget=None) -> None:
        rect = self.boundingRect()
        painter.fillRect(rect, Qt.GlobalColor.white)
        dpr = painter.device().devicePixelRatioF() if painter.device() else 1.0
        zoom = abs(painter.worldTransform().m11()) * dpr
        zoom = min(zoom, MAX_RENDER_SIDE / max(self.w, self.h))
        zoom = max(zoom, 0.1)
        if self._img is None or abs(self._img_zoom - zoom) / zoom > 0.02:
            try:
                self._img = render_page(self.doc[self.index], zoom)
                self._img_zoom = zoom
                self._cache.touch(self)
            except Exception:
                self._img = None
        if self._img is not None:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawImage(rect, self._img)
        pen = QPen(QColor("#b8bec6"))
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.drawRect(rect)


class PageCache:
    """그려 둔 페이지 이미지를 최근 몇 장만 남긴다."""

    def __init__(self, limit: int = 6):
        self.limit = limit
        self._items: list[PageItem] = []

    def touch(self, item: PageItem) -> None:
        if item in self._items:
            self._items.remove(item)
        self._items.append(item)
        while len(self._items) > self.limit:
            self._items.pop(0).drop_image()

    def clear(self) -> None:
        self._items.clear()


class ZoomView(QGraphicsView):
    zoomChanged = Signal(float)
    filesDropped = Signal(list)
    emptyClicked = Signal()

    def __init__(self, hint: str, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self._zoom = 1.0  # 장면 단위 1 이 논리 픽셀 몇 개인지
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setBackgroundBrush(QColor("#e9ecef"))
        self.setAcceptDrops(True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self._hint = QLabel(hint, self.viewport())
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setWordWrap(True)
        self._hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._hint.setStyleSheet("color:#5f6b7a; font-size:15px; background:transparent;")
        self._set_drop_highlight(False)

    # ---- 상태 -------------------------------------------------------------
    def is_empty(self) -> bool:
        raise NotImplementedError

    def content_rect(self) -> QRectF:
        """화면 맞춤의 기준이 되는 영역(장면 좌표)."""
        raise NotImplementedError

    def update_hint(self) -> None:
        self._hint.setVisible(self.is_empty())
        self._hint.setGeometry(self.viewport().rect().adjusted(24, 24, -24, -24))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.update_hint()

    # ---- 확대·축소 --------------------------------------------------------
    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, z: float) -> None:
        z = min(max(z, MIN_ZOOM), MAX_ZOOM)
        if abs(z - self._zoom) < 1e-9:
            return
        self._zoom = z
        self.setTransform(QTransform.fromScale(z, z))
        self.zoomChanged.emit(z)

    def zoom_in(self) -> None:
        self._zoom_centered(1.25)

    def zoom_out(self) -> None:
        self._zoom_centered(1 / 1.25)

    def _zoom_centered(self, factor: float) -> None:
        old = self.transformationAnchor()
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.set_zoom(self._zoom * factor)
        self.setTransformationAnchor(old)

    def fit_page(self) -> None:
        r = self.content_rect()
        if r.isEmpty():
            return
        for _ in range(2):  # 스크롤바가 생기거나 사라지면 남는 크기가 달라져 한 번 더 맞춘다
            vw = max(self.viewport().width() - 2, 50)
            vh = max(self.viewport().height() - 2, 50)
            self.set_zoom(min(vw / (r.width() + 24), vh / (r.height() + 24)))
        self.centerOn(r.center())

    def fit_width(self) -> None:
        r = self.content_rect()
        if r.isEmpty():
            return
        vw = max(self.viewport().width() - 24, 50)
        self.set_zoom(vw / r.width())
        self.centerOn(r.center().x(), self.mapToScene(self.viewport().rect().center()).y())

    def wheelEvent(self, e) -> None:
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            dy = e.angleDelta().y()
            if dy:
                self.set_zoom(self._zoom * (1.15 ** (dy / 120.0)))
            e.accept()
            return
        super().wheelEvent(e)

    # ---- 끌어다 놓기 ------------------------------------------------------
    def _set_drop_highlight(self, on: bool) -> None:
        color = "#2b7de9" if on else "#cfd6de"
        width = 3 if on else 1
        self.setStyleSheet(f"ZoomView {{ border: {width}px solid {color}; }}" + SCROLLBAR_STYLE)

    @staticmethod
    def _local_files(e) -> list[str]:
        md = e.mimeData()
        if not md.hasUrls():
            return []
        return [u.toLocalFile() for u in md.urls() if u.isLocalFile()]

    def accepts_file(self, path: str) -> bool:
        return os.path.splitext(path)[1].lower() == ".pdf"

    def dragEnterEvent(self, e) -> None:
        if self._local_files(e):
            self._set_drop_highlight(True)
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e) -> None:
        if self._local_files(e):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e) -> None:
        self._set_drop_highlight(False)

    def dropEvent(self, e) -> None:
        self._set_drop_highlight(False)
        files = self._local_files(e)
        if files:
            e.acceptProposedAction()
            self.filesDropped.emit(files)
