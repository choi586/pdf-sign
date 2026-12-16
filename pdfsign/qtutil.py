"""Qt 와 PIL / PyMuPDF 사이의 변환."""
from __future__ import annotations

import pymupdf
from PIL import Image
from PySide6.QtGui import QImage, QPixmap


def pil_to_qimage(img: Image.Image) -> QImage:
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    q = QImage(data, img.width, img.height, img.width * 4, QImage.Format.Format_RGBA8888)
    return q.copy()  # data 버퍼와 분리


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    return QPixmap.fromImage(pil_to_qimage(img))


def qimage_to_pil(q: QImage) -> Image.Image:
    q = q.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = q.width(), q.height()
    buf = bytes(q.constBits())
    stride = q.bytesPerLine()
    return Image.frombuffer("RGBA", (w, h), buf, "raw", "RGBA", stride, 1).copy()


def png_to_qpixmap(png: bytes) -> QPixmap:
    pm = QPixmap()
    pm.loadFromData(png, "PNG")
    return pm


def render_page(page: pymupdf.Page, zoom: float, clip: pymupdf.Rect | None = None) -> QImage:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
    q = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888)
    return q.copy()


def render_page_pil(page: pymupdf.Page, zoom: float, clip: pymupdf.Rect | None = None) -> Image.Image:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=clip, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("RGBA")
