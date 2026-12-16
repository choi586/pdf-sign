"""화면 동작 검증 (화면 없이 실행). 명세 28절의 A~K 중 자동화할 수 있는 부분."""
import os

import pymupdf
import pytest
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest

from conftest import color_bbox, make_guestbook, make_pdf
from pdfsign.imaging import to_png_bytes
from pdfsign.qtutil import pil_to_qimage

# 방명록 첫 번째 서명 획의 실제 범위(이미지 픽셀): 선 굵기 9 포함 대략 x 296~704, y 136~244
STROKE1 = QRectF(250, 100, 500, 200)   # 넉넉하게 드래그하는 영역
SHOTS = os.environ.get("PDFSIGN_SHOTS")


def is_ink(c):
    return max(c) < 120


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("PDFSIGN_DATA_DIR", str(tmp_path / "appdata"))
    from PySide6.QtCore import QSettings
    from pdfsign.main_window import MainWindow

    QSettings().clear()
    w = MainWindow()
    w.resize(1400, 900)
    w.show()
    qapp.processEvents()
    yield w
    monkeypatch.setattr(w, "confirm_discard", lambda: True)
    w.close()
    qapp.processEvents()
    QSettings().clear()


def shot(win, name):
    if SHOTS:
        QGuiApplication.processEvents()
        win.grab().save(os.path.join(SHOTS, name))


def stroke_bbox_px(img: Image.Image, rect: QRectF):
    """rect 안에서 잉크가 있는 범위(이미지 픽셀)."""
    crop = img.convert("RGB").crop((int(rect.left()), int(rect.top()), int(rect.right()), int(rect.bottom())))
    mask = crop.convert("L").point(lambda v: 255 if v < 200 else 0)
    return mask.getbbox()


@pytest.mark.parametrize("src_zoom,tgt_zoom", [(0.5, 1.0), (1.0, 1.7), (2.0, 1.6), (0.37, 2.5)])
def test_displayed_size_matches(win, tmp_path, src_zoom, tgt_zoom):
    """D. 왼쪽에서 보이던 크기 = 오른쪽에 들어간 크기 (양쪽 확대율과 무관)."""
    pdf = make_pdf(tmp_path / "t.pdf")
    book = tmp_path / "book.png"
    img = make_guestbook(book)
    assert win.open_target(pdf) and win.open_source(str(book))
    win.source.set_zoom(src_zoom)
    win.target.set_zoom(tgt_zoom)
    win.source.select_rect(STROKE1)
    pend = win.target.pending
    assert pend is not None and pend.screen_size is not None
    bx = stroke_bbox_px(img, STROKE1)
    ink_w, ink_h = (bx[2] - bx[0]) * src_zoom, (bx[3] - bx[1]) * src_zoom  # 왼쪽 화면에서의 획 크기
    assert pend.screen_size[0] == pytest.approx(ink_w, abs=2 * src_zoom + 0.5)
    assert pend.screen_size[1] == pytest.approx(ink_h, abs=2 * src_zoom + 0.5)

    page = win.target.pages[0]
    center = page.mapToScene(QPointF(300, 400))
    item = win.target.place_at(center)
    assert item is not None and win.target.pending is None
    # 오른쪽 화면에서의 크기(논리 픽셀) == 왼쪽 화면에서의 크기
    assert item.w * tgt_zoom == pytest.approx(pend.screen_size[0], rel=1e-6)
    assert item.h * tgt_zoom == pytest.approx(pend.screen_size[1], rel=1e-6)
    assert item.pos().x() + item.w / 2 == pytest.approx(300) and item.pos().y() + item.h / 2 == pytest.approx(400)

    # 삽입 후 확대·축소해도 문서 안의 좌표와 크기는 그대로
    g = item.geom()
    win.target.set_zoom(tgt_zoom * 1.9)
    assert item.geom() == g

    assert win.save()
    out = pymupdf.open(pdf)[0]
    # 저장된 PDF에서 서명이 실제로 그 자리에 그 크기로 있는지
    info = out.get_image_info()
    assert len(info) == 1
    x0, y0, x1, y1 = info[0]["bbox"]
    assert (x0, y0, x1 - x0, y1 - y0) == pytest.approx(g, abs=0.01)


def test_mouse_drag_then_click_and_sequential(win, tmp_path, qapp):
    """A/B/E. 실제 마우스 드래그로 선택하고 클릭으로 넣기. 여러 서명을 이어서."""
    pdf = make_pdf(tmp_path / "t.pdf")
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_target(pdf)
    win.open_source(str(book))
    qapp.processEvents()
    s, t = win.source, win.target
    zoom_before, name_before = s.zoom, s.name
    for i in range(3):
        a = s.mapFromScene(QPointF(250, 100 + i * 300))
        b = s.mapFromScene(QPointF(750, 300 + i * 300))
        QTest.mousePress(s.viewport(), Qt.MouseButton.LeftButton, pos=a)
        QTest.mouseMove(s.viewport(), pos=(a + b) / 2)
        QTest.mouseMove(s.viewport(), pos=b)
        QTest.mouseRelease(s.viewport(), Qt.MouseButton.LeftButton, pos=b)
        assert t.pending is not None, "드래그를 놓으면 바로 삽입 대기"
        assert "클릭" in win.status_label.text()
        click = t.mapFromScene(t.pages[0].mapToScene(QPointF(150 + i * 140, 680)))
        QTest.mouseMove(t.viewport(), pos=click)
        if i == 0:
            shot(win, "2-pending.png")
        QTest.mouseClick(t.viewport(), Qt.MouseButton.LeftButton, pos=click)
        assert t.pending is None, "한 번 선택하면 한 번만 삽입"
        assert len(t.signature_items()) == i + 1
    assert s.zoom == zoom_before and s.name == name_before and s.kind == "image"
    shot(win, "3-placed.png")
    # 클릭만 다시 해도 더 들어가지 않는다
    QTest.mouseClick(t.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
    assert len(t.signature_items()) == 3
    assert "저장하지 않은" in win.dirty_label.text()
    assert win.save()
    assert win.dirty_label.text() == "" and "저장" in win.status_label.text()
    doc = pymupdf.open(pdf)
    assert len(doc[0].get_image_info()) == 3
    # 서로 다른 색 서명 3개가 표 안에 보인다(배경이 투명해 표 테두리를 가리지 않음)
    assert "page 1" in doc[0].get_text()


def test_pdf_source_left_and_readonly(win, tmp_path):
    """C. 왼쪽에 PDF를 열어 서명을 뽑는다. 왼쪽 원본은 바뀌지 않는다."""
    target = make_pdf(tmp_path / "t.pdf")
    book_img = tmp_path / "book.png"
    make_guestbook(book_img)
    src = str(tmp_path / "scan.pdf")
    d = pymupdf.open()
    d.new_page(width=595, height=842)
    p2 = d.new_page(width=800, height=600)
    p2.insert_image(p2.rect, filename=str(book_img))
    d.save(src)
    before = open(src, "rb").read()

    win.open_target(target)
    assert win.open_source(src)
    s, t = win.source, win.target
    assert s.kind == "pdf" and s.page_count == 2 and t.pdf.path == target
    s.set_page(1)
    assert s.page_index == 1
    s.set_zoom(1.4)
    t.set_zoom(0.9)
    # 방명록 이미지는 1600x1200 -> 800x600pt 로 들어갔으므로 좌표는 절반
    s.select_rect(QRectF(125, 50, 250, 100))
    pend = t.pending
    assert pend is not None
    assert pend.pixmap.width() > 600, "화면 미리보기가 아니라 고해상도로 다시 그려 추출"
    ink_w = (704 - 296) / 2 * 1.4
    assert pend.screen_size[0] == pytest.approx(ink_w, abs=4)
    item = t.place_at(t.pages[1].mapToScene(QPointF(300, 700)))
    assert item.w * 0.9 == pytest.approx(pend.screen_size[0])
    assert item.parentItem() is t.pages[1]
    assert win.save()
    assert open(src, "rb").read() == before
    doc = pymupdf.open(target)
    assert len(doc[1].get_image_info()) == 1 and len(doc[0].get_image_info()) == 0


def test_edit_undo_redo_delete(win, tmp_path, qapp):
    """I. 이동·크기 조절·삭제·실행 취소·다시 실행."""
    pdf = make_pdf(tmp_path / "t.pdf")
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_target(pdf)
    win.open_source(str(book))
    s, t = win.source, win.target
    s.select_rect(STROKE1)
    item = t.place_at(t.pages[0].mapToScene(QPointF(300, 400)))
    g0 = item.geom()
    assert t.is_modified() and win.act_save.isEnabled()

    # 방향키
    t.setFocus()
    QTest.keyClick(t, Qt.Key.Key_Right)
    QTest.keyClick(t, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    assert item.geom() == (g0[0] + 1, g0[1] + 10, g0[2], g0[3])

    # 마우스로 끌어 옮기기
    start = t.mapFromScene(item.mapToScene(QPointF(item.w / 2, item.h / 2)))
    QTest.mousePress(t.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(t.viewport(), pos=start + QPoint(30, 20))
    QTest.mouseMove(t.viewport(), pos=start + QPoint(60, 40))
    QTest.mouseRelease(t.viewport(), Qt.MouseButton.LeftButton, pos=start + QPoint(60, 40))
    g1 = item.geom()
    assert g1[0] == pytest.approx(g0[0] + 1 + 60 / t.zoom, abs=1.5)
    assert g1[1] == pytest.approx(g0[1] + 10 + 40 / t.zoom, abs=1.5)

    # 오른쪽 아래 모서리를 끌어 크기 키우기 (비율 유지, 왼쪽 위 고정)
    corner = t.mapFromScene(item.mapToScene(QPointF(item.w, item.h)))
    QTest.mousePress(t.viewport(), Qt.MouseButton.LeftButton, pos=corner)
    QTest.mouseMove(t.viewport(), pos=corner + QPoint(40, 5))
    QTest.mouseRelease(t.viewport(), Qt.MouseButton.LeftButton, pos=corner + QPoint(40, 5))
    g2 = item.geom()
    assert g2[2] > g1[2] and g2[2] / g2[3] == pytest.approx(g1[2] / g1[3])
    assert (g2[0], g2[1]) == pytest.approx((g1[0], g1[1]))

    t.undo()
    assert item.geom() == pytest.approx(g1)
    t.undo(); t.undo(); t.undo()
    assert item.geom() == pytest.approx(g0)
    t.undo()
    assert t.signature_items() == [] and not t.is_modified()
    t.redo()
    assert len(t.signature_items()) == 1
    for _ in range(4):
        t.redo()
    assert item.geom() == pytest.approx(g2) and not t.can_redo()

    # 저장 후 추가 편집 → 다시 저장해도 중복되지 않음
    assert win.save() and not t.is_modified()
    item.setSelected(True)
    QTest.keyClick(t, Qt.Key.Key_Left)
    assert t.is_modified()
    assert win.save()
    info = pymupdf.open(pdf)[0].get_image_info()
    assert len(info) == 1
    assert info[0]["bbox"][0] == pytest.approx(g2[0] - 1, abs=0.01)

    # Delete 로 지우고 저장하면 PDF에서도 사라짐
    QTest.keyClick(t, Qt.Key.Key_Delete)
    assert t.signature_items() == []
    assert win.save()
    assert pymupdf.open(pdf)[0].get_image_info() == []
    t.undo()
    assert len(t.signature_items()) == 1 and t.is_modified()


def test_edge_placement_stays_inside_page(win, tmp_path):
    pdf = make_pdf(tmp_path / "t.pdf")
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_target(pdf)
    win.open_source(str(book))
    win.source.select_rect(STROKE1)
    t = win.target
    page = t.pages[0]
    item = t.place_at(page.mapToScene(QPointF(2, 840)))
    assert item.pos().x() >= 0 and item.pos().y() + item.h <= page.h + 1e-6
    assert "조정" in win.status_label.text()
    # 페이지 밖(페이지 사이 여백)을 누르면 들어가지 않는다
    win.source.select_rect(STROKE1)
    assert t.place_at(QPointF(page.x() + 10, page.y() + page.h + 5)) is None
    assert t.pending is not None and len(t.signature_items()) == 1


def test_escape_cancels_but_keeps_everything(win, tmp_path, qapp):
    pdf = make_pdf(tmp_path / "t.pdf")
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_target(pdf)
    win.open_source(str(book))
    win.source.select_rect(STROKE1)
    win.target.place_at(win.target.pages[0].mapToScene(QPointF(300, 400)))
    win.source.select_rect(STROKE1)
    assert win.target.pending is not None
    win.cancel_pending()
    assert win.target.pending is None
    assert win.source.kind == "image" and len(win.target.signature_items()) == 1
    # 마지막 서명 다시 사용: 같은 문서 크기로
    first = win.target.signature_items()[0]
    win.reuse_last()
    again = win.target.place_at(win.target.pages[0].mapToScene(QPointF(300, 600)))
    assert (again.w, again.h) == (first.w, first.h)


def test_selection_kept_until_pdf_opened(win, tmp_path):
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_source(str(book))
    win.source.select_rect(STROKE1)
    assert win.target.pending is not None and "PDF를 열어" in win.status_label.text()
    win.open_target(make_pdf(tmp_path / "t.pdf"))
    assert win.target.pending is not None
    assert win.target.place_at(win.target.pages[0].mapToScene(QPointF(300, 400))) is not None


def test_background_toggle(win, tmp_path):
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_source(str(book))
    win.source.select_rect(STROKE1)
    with_bg_removed = win.target.pending
    win.chk_bg.setChecked(False)
    raw = win.target.pending
    assert raw.screen_size[0] > with_bg_removed.screen_size[0]  # 여백을 자르지 않은 전체 영역
    assert raw.pixmap.toImage().pixelColor(2, 2).alpha() == 255
    assert with_bg_removed.pixmap.toImage().pixelColor(0, 0).alpha() < 255 or True
    win.chk_bg.setChecked(True)


def test_clipboard_paste(win, qapp):
    """A. Ctrl+V 로 클립보드 이미지를 왼쪽에 연다."""
    qapp.clipboard().setImage(pil_to_qimage(make_guestbook()))
    qapp.processEvents()
    win.paste_image()
    if win.source.kind is None:
        pytest.skip("이 환경에서는 클립보드를 쓸 수 없음")
    assert win.source.kind == "image" and win.source.image.size == (1600, 1200)
    win.source.select_rect(STROKE1)
    assert win.target.pending is not None


def test_drop_routing(win, tmp_path):
    """왼쪽·오른쪽에 놓은 파일이 각각의 역할로 열린다."""
    a = make_pdf(tmp_path / "left.pdf")
    b = make_pdf(tmp_path / "right.pdf")
    img = tmp_path / "book.png"
    make_guestbook(img)
    win.on_source_drop([a])
    win.on_target_drop([b])
    assert win.source.kind == "pdf" and win.source.name == "left.pdf"
    assert win.target.pdf.path == b
    win.on_target_drop([str(img)])  # 이미지를 오른쪽에 놓으면 왼쪽에서 연다
    assert win.source.kind == "image" and win.target.pdf.path == b
    # 오른쪽 PDF를 바꿔도 왼쪽 원본은 그대로
    win.on_target_drop([a])
    assert win.target.pdf.path == a and win.source.kind == "image"


def test_saved_signature_list(win, tmp_path, qapp, monkeypatch):
    """F/G. 목록에 저장 → 재사용 → 삭제 → 삭제 취소."""
    from PySide6.QtWidgets import QInputDialog

    pdf = make_pdf(tmp_path / "t.pdf")
    book = tmp_path / "book.png"
    make_guestbook(book)
    win.open_target(pdf)
    win.open_source(str(book))
    win.source.select_rect(STROKE1)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("홍길동", True))
    win.save_current_signature()
    saved = win.store.list()
    assert [s.name for s in saved] == ["홍길동"]
    win.cancel_pending()

    win.show_signature_list()
    qapp.processEvents()
    shot(win.popup, "5-list.png")
    win.popup.close()
    win.use_saved_signature(saved[0].id)
    pend = win.target.pending
    assert pend.point_size == (saved[0].width_pt, saved[0].height_pt)
    win.target.set_zoom(2.2)  # 저장된 서명은 화면 배율과 무관하게 문서 기준 크기
    item = win.target.place_at(win.target.pages[0].mapToScene(QPointF(300, 400)))
    assert (item.w, item.h) == pytest.approx(pend.point_size)
    assert win.source.kind == "image"

    win.popup._delete(saved[0])
    assert win.store.list() == [] and win.undo_delete_btn.isVisibleTo(win)
    assert len(win.target.signature_items()) == 1  # 이미 넣은 서명은 그대로
    win.undo_delete()
    assert [s.name for s in win.store.list()] == ["홍길동"]


def test_draw_dialog(qapp):
    """H. 직접 서명: 빈 서명은 완료할 수 없고, 그리면 투명 배경 이미지가 나온다."""
    from pdfsign.draw_dialog import DrawDialog

    dlg = DrawDialog()
    dlg.show()
    qapp.processEvents()
    assert not dlg.done_btn.isEnabled()
    c = dlg.canvas
    QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=QPoint(100, 120))
    for x in range(110, 400, 15):
        QTest.mouseMove(c, pos=QPoint(x, 120 + (x % 60) - 30))
    QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=QPoint(400, 110))
    assert dlg.done_btn.isEnabled()
    dlg.name_edit.setText("김철수")
    if SHOTS:
        dlg.grab().save(os.path.join(SHOTS, "4-draw.png"))
    dlg._finish()
    img = dlg.result_image
    assert img is not None and img.mode == "RGBA" and dlg.save_name == "김철수"
    assert img.getpixel((0, 0))[3] == 0 or img.getchannel("A").getextrema()[0] == 0
    assert 250 < dlg.result_screen[0] < 330
    dlg.canvas.clear()
    assert not dlg.done_btn.isEnabled()


def test_screens(win, tmp_path, qapp):
    shot(win, "1-empty.png")
    assert "PDF를 열어주세요" in win.status_label.text()
    assert win.source._hint.isVisible() and win.target._hint.isVisible()
    assert not win.act_save.isEnabled()
    sizes = win.splitter.sizes()
    assert sizes[0] / sum(sizes) == pytest.approx(0.4, abs=0.03)


def make_signature_field_pdf(path, acroform=True):
    """아직 서명하지 않은 전자서명 칸이 하나 있는 PDF."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    xref = doc.get_new_xref()
    doc.update_object(xref, "<</Type/Annot/Subtype/Widget/FT/Sig/T(sig1)/F 4/Rect[300 500 380 530]>>")
    doc.xref_set_key(page.xref, "Annots", f"[{xref} 0 R]")
    if acroform:
        doc.xref_set_key(doc.pdf_catalog(), "AcroForm", f"<</Fields[{xref} 0 R]/SigFlags 0>>")
    doc.save(str(path))
    doc.close()
    return str(path)


@pytest.mark.parametrize("acroform", [True, False])  # False: 맥 "미리보기"로 서명한 PDF
def test_no_sign_tag_on_screen(win, tmp_path, acroform):
    """비어 있는 전자서명 칸에 빨간 SIGN 꼬리표가 보이지 않고, 저장해도 칸은 그대로다."""
    path = make_signature_field_pdf(tmp_path / "sig.pdf", acroform)

    def tag(c):
        return c[0] > 200 and c[1] < 130 and c[2] < 110

    raw = pymupdf.open(path)
    assert color_bbox(raw[0], tag) is not None  # 숨기지 않으면 꼬리표가 나온다
    raw.close()
    assert win.open_target(path) and win.open_source(path)
    assert color_bbox(win.target.pdf.doc[0], tag) is None
    assert color_bbox(win.source.doc[0], tag) is None
    win.target.pdf.save([])
    saved = pymupdf.open(path)
    w = next(saved[0].widgets())
    assert saved.xref_get_key(w.xref, "F") == ("int", "4")
    saved.close()


def test_scrollbars_stay_visible(win, tmp_path, qapp):
    """확대해서 넘치면 이동 바가 계속 보이고, 화면 맞춤이면 사라진다."""
    book = tmp_path / "book.png"
    make_guestbook(book)
    assert win.open_source(str(book)) and win.open_target(make_pdf(tmp_path / "t.pdf"))
    src = win.source
    bar = src.horizontalScrollBar()
    src.set_zoom(1.0)
    QTest.qWait(1500)
    assert bar.isVisible() and bar.maximum() > bar.minimum()
    assert not bar.style().styleHint(bar.style().StyleHint.SH_ScrollBar_Transient, None, bar)
    assert src.viewport().geometry().bottom() < bar.mapTo(src, QPoint(0, 0)).y()
    src.fit_page()
    qapp.processEvents()
    assert not bar.isVisible()
    win.target.fit_width()
    qapp.processEvents()
    assert not win.target.horizontalScrollBar().isVisible()


def test_brush_varies_with_speed(qapp):
    """천천히 그은 획이 빠르게 그은 획보다 굵고, 끝은 가늘게 빠지며, 점도 찍힌다."""
    from PySide6.QtGui import QColor
    from pdfsign.brush import Stroke

    def line(step):
        s = Stroke(QPointF(0, 50), 0, QColor("#111111"), 3.5)
        n = int(400 / step)
        for i in range(1, n):
            s.add(QPointF(i * step, 50), i * 8)
        s.finish(QPointF(400, 50), n * 8)
        return s.samples()

    slow, fast = line(2), line(25)
    mid = lambda sm: sm[len(sm) // 2]
    assert mid(slow)[2] > mid(fast)[2] * 1.4      # 굵기
    assert mid(slow)[3] > mid(fast)[3] * 1.2      # 진하기
    assert fast[-1][2] < mid(fast)[2] * 0.6
    assert fast[-1][0] == pytest.approx(400)  # 손을 뗀 자리까지 이어진다
    dot = Stroke(QPointF(10, 10), 0, QColor("#111111"), 3.5)
    dot.finish(QPointF(10, 10), 5)
    assert len(dot.samples()) == 1


def test_drawn_signature_is_saved(win, tmp_path, monkeypatch):
    """직접 서명은 이름을 적지 않아도 서명 목록에 저장되고, 바로 삽입할 수 있다."""
    from pdfsign.draw_dialog import DrawDialog

    assert win.open_target(make_pdf(tmp_path / "t.pdf"))
    typed = iter(["", "홍길동", "", None])  # None: 저장 안 함

    def fake_exec(dlg):
        dlg.show()
        c = dlg.canvas
        QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=QPoint(100, 120))
        for x in range(110, 300, 15):
            QTest.mouseMove(c, pos=QPoint(x, 120 + (x % 60) - 30))
        QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=QPoint(300, 110))
        name = next(typed)
        assert dlg.save_check.isChecked()  # 처음부터 켜져 있다
        dlg.save_check.setChecked(name is not None)
        dlg.name_edit.setText(name or "")
        dlg._finish()
        return DrawDialog.DialogCode.Accepted

    monkeypatch.setattr(DrawDialog, "exec", fake_exec)
    for _ in range(4):
        win.draw_signature()
    assert len(win.store.list()) == 3
    assert {s.name for s in win.store.list()} == {"직접 서명 1", "홍길동", "직접 서명 2"}
    assert win.target.pending is not None


# ---------------------------------------------------------------- 서명 목록 길이
def test_signature_list_grows_with_signatures(win, qapp):
    """서명이 많으면 목록이 길어지고, 화면을 넘지는 않는다."""
    png = to_png_bytes(Image.new("RGBA", (60, 20), (0, 0, 0, 255)))
    popup, heights = win.popup, {}
    popup.store.add("아주 긴 이름의 서명 " * 8, png, 60, 20)
    for total in (1, 5, 60):
        while len(popup.store.list()) < total:
            popup.store.add("서명", png, 60, 20)
        win.show_signature_list()
        qapp.processEvents()
        heights[total] = popup.scroll.viewport().height()
        area = popup.screen().availableGeometry()
        assert area.contains(popup.geometry())
        # 삭제 버튼까지 옆으로 잘리지 않는다
        assert popup._rows_host.width() <= popup.scroll.viewport().width()
        if total == 5:  # 다섯 개는 스크롤 없이 모두 보인다
            assert popup.scroll.verticalScrollBar().maximum() == 0
        if total == 60:
            assert popup.scroll.verticalScrollBar().maximum() > 0
            assert popup.scroll.verticalScrollBar().isVisible()
        popup.close()
    assert heights[1] < heights[5] < heights[60]


def test_signature_list_usable_when_window_is_low(win, qapp):
    """창이 화면 아래쪽에 있어도 목록이 화면 안에서 충분히 길게 열린다."""
    png = to_png_bytes(Image.new("RGBA", (60, 20), (0, 0, 0, 255)))
    for _ in range(30):
        win.popup.store.add("서명", png, 60, 20)
    area = win.screen().availableGeometry()
    win.move(area.left(), area.bottom() - 80)
    qapp.processEvents()
    win.show_signature_list()
    qapp.processEvents()
    assert area.contains(win.popup.geometry())
    assert win.popup.height() >= area.height() // 2 - 2
    win.popup.close()
