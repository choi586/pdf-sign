"""왼쪽: 서명 가져오기 (이미지 또는 PDF, 읽기 전용)."""
from __future__ import annotations

import math
import os

import pymupdf
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen
from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsRectItem

from .imaging import IMAGE_EXTS
from .qtutil import pil_to_qpixmap, render_page_pil
from .views import PageCache, PageItem, ZoomView

EXTRACT_DPI = 600          # PDF에서 서명을 뽑을 때의 해상도
EXTRACT_MAX_SIDE = 3000    # 뽑아낸 서명 이미지의 최대 픽셀 변
MIN_SELECTION_PX = 5       # 이보다 작은 드래그는 선택으로 보지 않는다

HINT = "이미지 또는 PDF를 여기에 끌어다 놓으세요.\n화면 캡처는 Ctrl+V로 붙여넣으세요."


class SourceView(ZoomView):
    selectionMade = Signal()
    selectionCleared = Signal()
    contentChanged = Signal()
    pageChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(HINT, parent)
        self.kind: str | None = None
        self.name = ""
        self.image: Image.Image | None = None
        self.doc: pymupdf.Document | None = None
        self.page_index = 0
        self._content_item = None
        self._cache = PageCache(limit=2)
        self.selection: QRectF | None = None
        self._sel_item: QGraphicsRectItem | None = None
        self._drag_start: QPointF | None = None
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)

    # ---- 상태 -------------------------------------------------------------
    def is_empty(self) -> bool:
        return self.kind is None

    def content_rect(self) -> QRectF:
        if self._content_item is None:
            return QRectF()
        return self._content_item.sceneBoundingRect()

    def accepts_file(self, path: str) -> bool:
        ext = os.path.splitext(path)[1].lower()
        return ext == ".pdf" or ext in IMAGE_EXTS

    @property
    def page_count(self) -> int:
        return self.doc.page_count if self.doc is not None else 0

    # ---- 불러오기 ---------------------------------------------------------
    def clear(self) -> None:
        self.scene().clear()
        self._cache.clear()
        self._content_item = None
        self._sel_item = None
        self.selection = None
        if self.doc is not None:
            self.doc.close()
        self.doc = None
        self.image = None
        self.kind = None
        self.name = ""
        self.page_index = 0
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_hint()
        self.contentChanged.emit()

    def load_image(self, img: Image.Image, name: str) -> None:
        self.clear()
        self.kind = "image"
        self.name = name
        self._show_image(img, fit=True)
        self.contentChanged.emit()

    def _show_image(self, img: Image.Image, fit: bool) -> None:
        self.scene().clear()
        self._sel_item = None
        self.selection = None
        self.image = img.convert("RGBA")
        item = QGraphicsPixmapItem(pil_to_qpixmap(self.image))
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(item)
        self._content_item = item
        self.setSceneRect(item.sceneBoundingRect().adjusted(-12, -12, 12, 12))
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.update_hint()
        if fit:
            # 작업 영역보다 큰 이미지만 화면에 맞춰 줄인다(작은 이미지는 원래 크기)
            vw = max(self.viewport().width() - 24, 50)
            vh = max(self.viewport().height() - 24, 50)
            self.set_zoom(min(1.0, vw / self.image.width, vh / self.image.height))
            self.centerOn(item.sceneBoundingRect().center())

    def load_pdf(self, doc: pymupdf.Document, name: str) -> None:
        """doc 은 메모리에서 연 문서여야 한다(원본 파일은 건드리지 않는다)."""
        self.clear()
        self.kind = "pdf"
        self.name = name
        self.doc = doc
        self._show_page(0, fit=True)
        self.contentChanged.emit()

    def _show_page(self, index: int, fit: bool) -> None:
        self.scene().clear()
        self._cache.clear()
        self._sel_item = None
        self.selection = None
        self.page_index = index
        item = PageItem(self.doc, index, self._cache)
        self.scene().addItem(item)
        self._content_item = item
        self.setSceneRect(item.sceneBoundingRect().adjusted(-12, -12, 12, 12))
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.update_hint()
        if fit:
            self.fit_page()
        self.pageChanged.emit(index)

    def set_page(self, index: int) -> None:
        if self.kind != "pdf":
            return
        index = min(max(index, 0), self.page_count - 1)
        if index != self.page_index:
            had = self.selection is not None
            self._show_page(index, fit=False)
            if had:
                self.selectionCleared.emit()

    def rotate_image(self) -> None:
        """이미지를 시계 방향으로 90도 돌린다(화면용 사본만, 원본 파일은 그대로)."""
        if self.kind != "image":
            return
        had = self.selection is not None
        self._show_image(self.image.transpose(Image.Transpose.ROTATE_270), fit=True)
        if had:
            self.selectionCleared.emit()

    # ---- 영역 선택 --------------------------------------------------------
    def _clamp(self, p: QPointF) -> QPointF:
        r = self.content_rect()
        return QPointF(min(max(p.x(), r.left()), r.right()), min(max(p.y(), r.top()), r.bottom()))

    def _draw_selection(self, rect: QRectF) -> None:
        if self._sel_item is None:
            pen = QPen(QColor("#1a73e8"), 2)
            pen.setCosmetic(True)
            self._sel_item = QGraphicsRectItem()
            self._sel_item.setPen(pen)
            self._sel_item.setBrush(QBrush(QColor(26, 115, 232, 40)))
            self._sel_item.setZValue(10)
            self.scene().addItem(self._sel_item)
        self._sel_item.setRect(rect)
        self._sel_item.setVisible(True)

    def clear_selection(self) -> None:
        self.selection = None
        if self._sel_item is not None:
            self._sel_item.setVisible(False)

    def select_all(self) -> None:
        if self.is_empty():
            return
        self.selection = self.content_rect()
        self._draw_selection(self.selection)
        self.selectionMade.emit()

    def select_rect(self, rect: QRectF) -> None:
        """장면 좌표의 사각형을 선택한다(드래그를 마친 것과 같다)."""
        rect = rect.normalized().intersected(self.content_rect())
        if rect.width() * self.zoom < MIN_SELECTION_PX or rect.height() * self.zoom < MIN_SELECTION_PX:
            had = self.selection is not None
            self.clear_selection()
            if had:
                self.selectionCleared.emit()
            return
        self.selection = rect
        self._draw_selection(rect)
        self.selectionMade.emit()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            if self.is_empty():
                self.emptyClicked.emit()
            else:
                self._drag_start = self._clamp(self.mapToScene(e.position().toPoint()))
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._drag_start is not None:
            cur = self._clamp(self.mapToScene(e.position().toPoint()))
            self._draw_selection(QRectF(self._drag_start, cur).normalized())
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            cur = self._clamp(self.mapToScene(e.position().toPoint()))
            start, self._drag_start = self._drag_start, None
            self.select_rect(QRectF(start, cur))
            e.accept()
            return
        super().mouseReleaseEvent(e)

    # ---- 추출 -------------------------------------------------------------
    def extract(self) -> tuple[Image.Image, float, float] | None:
        """선택 영역의 이미지와, 지금 화면에서 보이는 크기(논리 픽셀)를 돌려준다.

        이미지는 원본 해상도에서 잘라내고(PDF는 고해상도로 다시 그려서),
        화면 미리보기 픽셀을 다시 캡처하지 않는다.
        """
        if self.selection is None:
            return None
        sel = self.selection
        if self.kind == "image":
            x0 = max(int(math.floor(sel.left())), 0)
            y0 = max(int(math.floor(sel.top())), 0)
            x1 = min(int(math.ceil(sel.right())), self.image.width)
            y1 = min(int(math.ceil(sel.bottom())), self.image.height)
            if x1 <= x0 or y1 <= y0:
                return None
            crop = self.image.crop((x0, y0, x1, y1))
            return crop, (x1 - x0) * self.zoom, (y1 - y0) * self.zoom
        if self.kind == "pdf":
            page = self.doc[self.page_index]
            clip = pymupdf.Rect(sel.left(), sel.top(), sel.right(), sel.bottom())
            side = max(clip.width, clip.height)
            z = min(EXTRACT_DPI / 72.0, EXTRACT_MAX_SIDE / side)
            img = render_page_pil(page, z, clip)
            return img, sel.width() * self.zoom, sel.height() * self.zoom
        return None
