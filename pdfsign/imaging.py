"""서명 이미지 처리: 불러오기, 흰색 배경 없애기, 여백 제거."""
from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


def load_image(path: str) -> Image.Image:
    """이미지 파일을 열어 EXIF 회전을 반영한 RGBA 이미지로 돌려준다."""
    with Image.open(path) as im:
        im.load()
        im = ImageOps.exif_transpose(im)
        return im.convert("RGBA")


def _min_channel(img: Image.Image) -> Image.Image:
    r, g, b = img.convert("RGB").split()
    return ImageChops.darker(ImageChops.darker(r, g), b)


def remove_white_background(img: Image.Image) -> Image.Image:
    """흰색(또는 흰색에 가까운 종이색) 배경을 투명하게 만든다.

    서명 색(검정·파랑·빨강)은 그대로 두고 알파만 계산한다.
    종이 밝기는 이미지에서 추정하므로 약간 누런/회색 종이도 처리한다.
    """
    img = img.convert("RGBA")
    m = _min_channel(img)  # 흰색에서 멀수록 값이 작다
    hist = m.histogram()
    total = sum(hist)
    # 밝은 쪽에서 내려오며 상위 40% 지점을 종이 밝기로 본다(서명 영역은 대부분 종이다)
    acc, paper = 0, 255
    for v in range(255, -1, -1):
        acc += hist[v]
        if acc >= total * 0.4:
            paper = v
            break
    paper = max(paper, 120)
    t_clear = paper - 24   # 이보다 밝으면 완전 투명
    t_solid = paper - 96   # 이보다 어두우면 완전 불투명
    span = max(t_clear - t_solid, 1)
    lut = []
    for v in range(256):
        if v >= t_clear:
            lut.append(0)
        elif v <= t_solid:
            lut.append(255)
        else:
            lut.append(round(255 * (t_clear - v) / span))
    alpha = m.point(lut)
    # 원래 투명했던 부분은 유지
    alpha = ImageChops.darker(alpha, img.getchannel("A"))
    out = img.copy()
    out.putalpha(alpha)
    return out


def content_bbox(img: Image.Image, threshold: int = 12) -> tuple[int, int, int, int] | None:
    """알파가 있는(보이는) 부분의 경계 상자. 비어 있으면 None."""
    alpha = img.getchannel("A").point(lambda v: 255 if v > threshold else 0)
    return alpha.getbbox()


def trim(img: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """투명한 여백을 잘라낸다. (잘라낸 이미지, 원본 기준 bbox)를 돌려준다."""
    box = content_bbox(img)
    if box is None:
        return img, (0, 0, img.width, img.height)
    return img.crop(box), box


def to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def from_png_bytes(data: bytes) -> Image.Image:
    im = Image.open(io.BytesIO(data))
    im.load()
    return im.convert("RGBA")
