import io
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymupdf
import pytest
from PIL import Image, ImageDraw


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    QCoreApplication.setOrganizationName("PDFSignTest")
    QCoreApplication.setApplicationName("PDFSignTest")
    app = QApplication.instance() or QApplication([])
    yield app


def make_pdf(path, pages=2, rotation=0, crop=False, text="회의록 Meeting Minutes"):
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 100), f"{text} page {i + 1}", fontsize=14, fontname="korea")
        page.draw_rect(pymupdf.Rect(60, 600, 540, 760), color=(0, 0, 0))
        if crop:
            page.set_cropbox(pymupdf.Rect(20, 30, 575, 812))
        if rotation:
            page.set_rotation(rotation)
    doc.set_toc([[1, "첫 장", 1]])
    doc.save(str(path))
    doc.close()
    return str(path)


def make_signature_png(color=(200, 20, 20, 255), size=(40, 20)):
    """왼쪽 절반은 지정색, 오른쪽 절반은 파랑인 방향 확인용 이미지."""
    img = Image.new("RGBA", size, color)
    d = ImageDraw.Draw(img)
    d.rectangle([size[0] // 2, 0, size[0], size[1]], fill=(20, 20, 200, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def make_guestbook(path=None, size=(1600, 1200)):
    """흰 종이에 서명 비슷한 획 세 개가 있는 방명록 이미지."""
    img = Image.new("RGB", size, (250, 249, 244))
    d = ImageDraw.Draw(img)
    for i, color in enumerate([(15, 15, 15), (20, 40, 180), (190, 30, 30)]):
        y = 200 + i * 300
        d.line([(300, y), (420, y - 60), (520, y + 40), (700, y - 20)], fill=color, width=9)
    if path:
        img.save(str(path))
    return img


def color_bbox(page, pred, zoom=1.0):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    px = im.load()
    xs, ys = [], []
    for y in range(im.height):
        for x in range(im.width):
            if pred(px[x, y]):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs) / zoom, min(ys) / zoom, (max(xs) + 1) / zoom, (max(ys) + 1) / zoom)


def is_red(c):
    return c[0] > 150 and c[1] < 80 and c[2] < 80


def is_blue(c):
    return c[2] > 150 and c[1] < 80 and c[0] < 80


def pixels(img):
    px = img.load()
    return [px[x, y] for y in range(img.height) for x in range(img.width)]
