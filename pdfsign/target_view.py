"""오른쪽: 서명할 문서 (PDF 표시, 서명 삽입·이동·크기 조절·삭제, 실행 취소)."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPixmapItem

from .coords import fit_into_page, screen_to_points
from .pdfdoc import Placement, TargetPdf
from .views import PageCache, PageItem, ZoomView

HINT = "서명을 삽입할 PDF를 여기에 끌어다 놓거나\n클릭하여 선택하세요."
PAGE_GAP = 14.0
HANDLE_PX = 10.0
MIN_SIZE_PT = 6.0


def shrink_pixmap(pm: QPixmap, w_px: float, h_px: float) -> QPixmap:
    """크게 줄여 보일 때 획이 끊기거나 옅어지지 않도록 미리 곱게 줄인다."""
    w, h = max(round(w_px), 1), max(round(h_px), 1)
    if pm.width() <= w or pm.height() <= h:
        return pm
    return pm.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                     Qt.TransformationMode.SmoothTransformation)


@dataclass
class Pending:
    """삽입 대기 중인 서명."""

    png: bytes
    pixmap: QPixmap
    screen_size: tuple[float, float] | None = None  # 왼쪽에서 보이던 크기(논리 픽셀)
    point_size: tuple[float, float] | None = None   # 문서 기준 크기(포인트)
    label: str = ""

    def size_pt(self, px_per_pt: float) -> tuple[float, float]:
        if self.point_size is not None:
            return self.point_size
        return screen_to_points(self.screen_size[0], self.screen_size[1], px_per_pt)


class SignatureItem(QGraphicsItem):
    """페이지 위에 놓인 서명. 부모는 PageItem 이고 좌표는 그 페이지의 포인트."""

    def __init__(self, view: "TargetView", png: bytes, pixmap: QPixmap, w: float, h: float):
        super().__init__()
        self.view = view
        self.png = png
        self.pixmap = pixmap
        self._shown: tuple[tuple[int, int], QPixmap] | None = None  # 화면 크기로 줄여 둔 것
        self.w, self.h = w, h
        self.setFlags(
            QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
            | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
            | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges
        )
        self.setAcceptHoverEvents(True)
        self.setZValue(5)
        self._resizing: int | None = None
        self._anchor = QPointF()
        self._start_geom: tuple[float, float, float, float] | None = None

    # ---- 모양 -------------------------------------------------------------
    def _hs(self) -> float:
        return HANDLE_PX / max(self.view.zoom, 1e-6)

    def body(self) -> QRectF:
        return QRectF(0, 0, self.w, self.h)

    def boundingRect(self) -> QRectF:
        m = self._hs()
        return self.body().adjusted(-m, -m, m, m)

    def _handles(self) -> list[QRectF]:
        s = self._hs()
        b = self.body()
        pts = [b.topLeft(), b.topRight(), b.bottomRight(), b.bottomLeft()]
        return [QRectF(p.x() - s / 2, p.y() - s / 2, s, s) for p in pts]

    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addRect(self.body())
        if self.isSelected():
            for r in self._handles():
                path.addRect(r)
        return path

    def zoom_changed(self) -> None:
        self.prepareGeometryChange()
        self.update()

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        dpr = painter.device().devicePixelRatioF() if painter.device() else 1.0
        k = abs(painter.worldTransform().m11()) * dpr
        key = (round(self.w * k), round(self.h * k))
        if self._shown is None or self._shown[0] != key:
            self._shown = (key, shrink_pixmap(self.pixmap, *key))
        pm = self._shown[1]
        painter.drawPixmap(self.body(), pm, QRectF(pm.rect()))
        if self.isSelected():
            pen = QPen(QColor("#1a73e8"), 1.5, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.body())
            pen = QPen(QColor("#1a73e8"), 1.5)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QColor("white"))
            for r in self._handles():
                painter.drawRect(r)

    # ---- 위치·크기 --------------------------------------------------------
    def geom(self) -> tuple[float, float, float, float]:
        return self.pos().x(), self.pos().y(), self.w, self.h

    def set_geom(self, g: tuple[float, float, float, float]) -> None:
        self.prepareGeometryChange()
        self.w, self.h = g[2], g[3]
        self.setPos(g[0], g[1])
        self.update()

    def _page_size(self) -> tuple[float, float] | None:
        p = self.parentItem()
        return (p.w, p.h) if isinstance(p, PageItem) else None

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange:
            size = self._page_size()
            if size is not None:
                x = min(max(value.x(), 0.0), max(size[0] - self.w, 0.0))
                y = min(max(value.y(), 0.0), max(size[1] - self.h, 0.0))
                return QPointF(x, y)
        return super().itemChange(change, value)

    def _handle_at(self, pos: QPointF) -> int | None:
        if not self.isSelected():
            return None
        for i, r in enumerate(self._handles()):
            if r.adjusted(-1, -1, 1, 1).contains(pos):
                return i
        return None

    def hoverMoveEvent(self, e) -> None:
        h = self._handle_at(e.pos())
        if h is None:
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        elif h in (0, 2):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e) -> None:
        self._start_geom = self.geom()
        h = self._handle_at(e.pos()) if e.button() == Qt.MouseButton.LeftButton else None
        if h is not None:
            self._resizing = h
            x, y, w, hh = self.geom()
            corners = [(x, y), (x + w, y), (x + w, y + hh), (x, y + hh)]
            ax, ay = corners[(h + 2) % 4]  # 반대쪽 모서리를 고정
            self._anchor = QPointF(ax, ay)
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._resizing is None:
            super().mouseMoveEvent(e)
            return
        p = self.mapToParent(e.pos())
        ax, ay = self._anchor.x(), self._anchor.y()
        aspect = self.w / self.h
        sx = -1.0 if self._resizing in (0, 3) else 1.0  # 고정점에서 뻗는 방향
        sy = -1.0 if self._resizing in (0, 1) else 1.0
        dx = max((p.x() - ax) * sx, 0.0)
        dy = max((p.y() - ay) * sy, 0.0)
        w = max(dx, dy * aspect, MIN_SIZE_PT)
        size = self._page_size()
        if size is not None:  # 페이지 밖으로 나가지 않게
            room_x = ax if sx < 0 else size[0] - ax
            room_y = ay if sy < 0 else size[1] - ay
            w = min(w, room_x, room_y * aspect)
        h = w / aspect
        x = ax - w if sx < 0 else ax
        y = ay - h if sy < 0 else ay
        self.set_geom((x, y, w, h))
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if self._resizing is not None:
            self._resizing = None
            e.accept()
        else:
            super().mouseReleaseEvent(e)
        if self._start_geom is not None and self._start_geom != self.geom():
            self.view.record_geometry(self, self._start_geom, self.geom())
        self._start_geom = None


class TargetView(ZoomView):
    placed = Signal()
    documentChanged = Signal()
    modifiedChanged = Signal(bool)
    undoStateChanged = Signal()
    pageChanged = Signal(int)
    pendingChanged = Signal()
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(HINT, parent)
        self.pdf: TargetPdf | None = None
        self.pages: list[PageItem] = []
        self._cache = PageCache(limit=6)
        self.pending: Pending | None = None
        self.last_used: Pending | None = None
        self._preview: QGraphicsPixmapItem | None = None
        self._undo: list[tuple] = []   # (undo_fn, redo_fn)
        self._undo_pos = 0
        self._clean_pos = 0
        self._current_page = 0
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.verticalScrollBar().valueChanged.connect(self._track_page)
        self.zoomChanged.connect(self._on_zoom)

    # ---- 문서 -------------------------------------------------------------
    def is_empty(self) -> bool:
        return self.pdf is None

    def content_rect(self) -> QRectF:
        if not self.pages:
            return QRectF()
        return self.pages[self._current_page].sceneBoundingRect()

    def set_document(self, pdf: TargetPdf | None) -> None:
        self.scene().clear()
        self._preview = None
        self._cache.clear()
        self.pages = []
        if self.pdf is not None:
            self.pdf.close()
        self.pdf = pdf
        self._undo, self._undo_pos, self._clean_pos = [], 0, 0
        self._current_page = 0
        if pdf is not None:
            widths = [pdf.doc[i].rect.width for i in range(pdf.page_count)]
            max_w = max(widths)
            y = 0.0
            for i in range(pdf.page_count):
                item = PageItem(pdf.doc, i, self._cache)
                item.setPos((max_w - item.w) / 2, y)
                self.scene().addItem(item)
                self.pages.append(item)
                y += item.h + PAGE_GAP
            self.setSceneRect(QRectF(-PAGE_GAP, -PAGE_GAP, max_w + 2 * PAGE_GAP, y + PAGE_GAP))
        else:
            self.setSceneRect(QRectF())
        self.update_hint()
        self._sync_cursor()
        if pdf is not None:
            self.fit_width()
            self.goto_page(0)
        self._make_preview()
        self.documentChanged.emit()
        self.undoStateChanged.emit()
        self.modifiedChanged.emit(False)
        self.pageChanged.emit(0)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def current_page(self) -> int:
        return self._current_page

    def fit_width(self) -> None:
        if not self.pages:
            return
        widest = max(self.pages, key=lambda p: p.w)
        keep = self._current_page
        for _ in range(2):  # 세로 스크롤바가 생기면 폭이 줄어 한 번 더 맞춘다
            vw = max(self.viewport().width() - 2, 50)
            self.set_zoom(vw / (widest.w + 2 * PAGE_GAP))  # 가로 스크롤이 생기지 않게 여백 포함
        self.goto_page(keep)

    def goto_page(self, index: int) -> None:
        if not self.pages:
            return
        index = min(max(index, 0), len(self.pages) - 1)
        page = self.pages[index]
        top = self.mapFromScene(QPointF(0, page.y() - PAGE_GAP / 2)).y()
        sb = self.verticalScrollBar()
        sb.setValue(sb.value() + top)
        self.centerOn(page.sceneBoundingRect().center().x(),
                      self.mapToScene(self.viewport().rect().center()).y())
        self._set_current(index)

    def _track_page(self) -> None:
        if not self.pages:
            return
        cy = self.mapToScene(self.viewport().rect().center()).y()
        best = 0
        for i, p in enumerate(self.pages):
            if p.y() - PAGE_GAP / 2 <= cy:
                best = i
        self._set_current(best)

    def _set_current(self, index: int) -> None:
        if index != self._current_page:
            self._current_page = index
            self.pageChanged.emit(index)

    def _on_zoom(self, _z: float) -> None:
        for it in self.signature_items():
            it.zoom_changed()
        self._update_preview_size()
        self._track_page()

    # ---- 서명 목록 --------------------------------------------------------
    def signature_items(self) -> list[SignatureItem]:
        out = []
        for page in self.pages:
            out.extend(c for c in page.childItems() if isinstance(c, SignatureItem))
        return out

    def placements(self) -> list[Placement]:
        out = []
        for page in self.pages:
            for c in page.childItems():
                if isinstance(c, SignatureItem):
                    out.append(Placement(page.index, c.pos().x(), c.pos().y(), c.w, c.h, c.png))
        return out

    def selected_items(self) -> list[SignatureItem]:
        return [i for i in self.scene().selectedItems() if isinstance(i, SignatureItem)]

    # ---- 실행 취소 --------------------------------------------------------
    def _push(self, undo_fn, redo_fn) -> None:
        del self._undo[self._undo_pos:]
        if self._clean_pos > self._undo_pos:
            self._clean_pos = -1  # 저장 시점으로는 더 이상 돌아갈 수 없다
        self._undo.append((undo_fn, redo_fn))
        self._undo_pos += 1
        self._emit_undo_state()

    def _emit_undo_state(self) -> None:
        self.undoStateChanged.emit()
        self.modifiedChanged.emit(self.is_modified())

    def can_undo(self) -> bool:
        return self._undo_pos > 0

    def can_redo(self) -> bool:
        return self._undo_pos < len(self._undo)

    def undo(self) -> None:
        if self.can_undo():
            self._undo_pos -= 1
            self._undo[self._undo_pos][0]()
            self._emit_undo_state()

    def redo(self) -> None:
        if self.can_redo():
            self._undo[self._undo_pos][1]()
            self._undo_pos += 1
            self._emit_undo_state()

    def is_modified(self) -> bool:
        return self._undo_pos != self._clean_pos

    def mark_saved(self) -> None:
        self._clean_pos = self._undo_pos
        self._emit_undo_state()

    def _attach(self, item: SignatureItem, page: PageItem) -> None:
        item.setParentItem(page)
        item.setVisible(True)

    def _detach(self, item: SignatureItem) -> None:
        item.setSelected(False)
        self.scene().removeItem(item)

    def record_geometry(self, item: SignatureItem, old, new) -> None:
        self._push(lambda: item.set_geom(old), lambda: item.set_geom(new))

    def delete_selected(self) -> int:
        items = self.selected_items()
        if not items:
            return 0
        pairs = [(it, it.parentItem()) for it in items]

        def do() -> None:
            for it, _ in pairs:
                self._detach(it)

        def undo() -> None:
            for it, page in pairs:
                self._attach(it, page)

        do()
        self._push(undo, do)
        return len(items)

    def nudge(self, dx: float, dy: float) -> None:
        for it in self.selected_items():
            old = it.geom()
            it.setPos(old[0] + dx, old[1] + dy)
            new = it.geom()
            if new != old:
                self.record_geometry(it, old, new)

    # ---- 삽입 대기 --------------------------------------------------------
    def set_pending(self, pending: Pending | None) -> None:
        self.pending = pending
        self._make_preview()
        self._sync_cursor()
        self.pendingChanged.emit()

    def cancel_pending(self) -> bool:
        if self.pending is None:
            return False
        self.set_pending(None)
        return True

    def reuse_last(self) -> bool:
        if self.last_used is None:
            return False
        self.set_pending(self.last_used)
        return True

    def _sync_cursor(self) -> None:
        if self.pdf is None:
            shape = Qt.CursorShape.PointingHandCursor
        elif self.pending is not None:
            shape = Qt.CursorShape.CrossCursor
        else:
            shape = Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(shape)

    def _make_preview(self) -> None:
        if self._preview is not None:
            self.scene().removeItem(self._preview)
            self._preview = None
        if self.pending is None or self.pdf is None:
            return
        item = QGraphicsPixmapItem(self.pending.pixmap)
        item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        item.setOpacity(0.55)
        item.setZValue(100)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        item.setVisible(False)
        self.scene().addItem(item)
        self._preview = item
        self._update_preview_size()

    def _update_preview_size(self) -> None:
        if self._preview is None or self.pending is None:
            return
        w, h = self.pending.size_pt(self.zoom)
        k = self.zoom * self.devicePixelRatioF()
        pm = shrink_pixmap(self.pending.pixmap, w * k, h * k)
        self._preview.setPixmap(pm)
        self._preview.setTransform(QTransform.fromScale(w / pm.width(), h / pm.height()))

    def _move_preview(self, scene_pos: QPointF) -> None:
        if self._preview is None:
            return
        w, h = self.pending.size_pt(self.zoom)
        self._preview.setPos(scene_pos.x() - w / 2, scene_pos.y() - h / 2)
        self._preview.setVisible(True)

    def page_at(self, scene_pos: QPointF) -> PageItem | None:
        for p in self.pages:
            if p.sceneBoundingRect().contains(scene_pos):
                return p
        return None

    def place_at(self, scene_pos: QPointF) -> SignatureItem | None:
        """삽입 대기 중인 서명을 scene_pos 를 중심으로 넣는다."""
        if self.pending is None or self.pdf is None:
            return None
        page = self.page_at(scene_pos)
        if page is None:
            self.message.emit("PDF 페이지 안쪽을 클릭하세요.")
            return None
        pend = self.pending
        w, h = pend.size_pt(self.zoom)
        local = page.mapFromScene(scene_pos)
        x, y, fw, fh = fit_into_page(local.x(), local.y(), w, h, page.w, page.h)
        adjusted = abs(fw - w) > 1e-6 or abs(x - (local.x() - w / 2)) > 1e-6 \
            or abs(y - (local.y() - h / 2)) > 1e-6
        item = SignatureItem(self, pend.png, pend.pixmap, fw, fh)
        item.setPos(x, y)
        self._attach(item, page)
        item.setPos(x, y)
        self._push(lambda: self._detach(item), lambda: self._attach(item, page))
        self.scene().clearSelection()
        item.setSelected(True)
        # 다시 쓸 때는 방금 들어간 문서 기준 크기를 그대로 쓴다
        self.last_used = Pending(pend.png, pend.pixmap, point_size=(fw, fh), label=pend.label)
        self.set_pending(None)
        self.setFocus()
        self.placed.emit()
        if adjusted:
            self.message.emit("서명이 페이지를 벗어나지 않도록 위치를 조정했습니다.")
        return item

    # ---- 입력 -------------------------------------------------------------
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            if self.pdf is None:
                self.emptyClicked.emit()
                e.accept()
                return
            if self.pending is not None:
                self.place_at(self.mapToScene(e.position().toPoint()))
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self.pending is not None and self.pdf is not None:
            self._move_preview(self.mapToScene(e.position().toPoint()))
        super().mouseMoveEvent(e)

    def leaveEvent(self, e) -> None:
        if self._preview is not None:
            self._preview.setVisible(False)
        super().leaveEvent(e)

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.selected_items():
            self.delete_selected()
            e.accept()
            return
        step = 10.0 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
        moves = {
            Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
            Qt.Key.Key_Up: (0, -step), Qt.Key.Key_Down: (0, step),
        }
        if key in moves and self.selected_items():
            self.nudge(*moves[key])
            e.accept()
            return
        super().keyPressEvent(e)
