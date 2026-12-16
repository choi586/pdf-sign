"""서명 이미지 처리: 불러오기, 흰색 배경 없애기, 여백 제거."""
from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageMath, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


INK_NONE, INK_FULL = 12, 28  # 종이보다 이만큼 어두우면: 여기까지 종이 / 여기부터 획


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

    흰 종이 위에 다시 놓았을 때 원본과 같은 진하기로 보이게 한다. 반투명하게 만든 만큼
    색을 진하게 되돌리지 않으면 연한 획과 가장자리가 두 번 옅어져 흐려 보인다.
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

    # 채널별로 종이보다 얼마나 어두운지(0=종이, 255=검정)
    to_dark = [max(0, min(255, round(255 - v * 255 / paper))) for v in range(256)]
    dark = m.point(to_dark)
    dhist = dark.histogram()
    ink = sum(dhist[INK_FULL:])
    # 획의 진한 쪽을 완전 불투명으로 본다
    acc, solid = 0, 255
    for v in range(255, INK_FULL - 1, -1):
        acc += dhist[v]
        if ink and acc >= ink * 0.3:
            solid = v
            break
    solid = max(solid, 96)

    # 종이 결·얼룩은 지우고, 그보다 진하면 원본의 진하기를 그대로 쓴다
    def keep(v: int) -> float:
        return min(max((v - INK_NONE) / (INK_FULL - INK_NONE), 0.0), 1.0)

    alpha = dark.point([min(round(v * keep(v) * 255 / solid), 255) for v in range(256)])
    opaque = dark.point([255 if v >= solid else 0 for v in range(256)])
    channels = []
    for ch in img.convert("RGB").split():
        # 반투명해진 만큼 색을 진하게: 흰 종이 위에서 다시 원본 색이 된다
        strong = ImageMath.lambda_eval(
            lambda a: a["convert"](255 - a["c"] * solid / a["max"](a["d"], 1), "L"),
            c=ch.point(to_dark), d=dark,
        )
        strong.paste(ch, mask=opaque)
        channels.append(strong)
    # 원래 투명했던 부분은 유지
    alpha = ImageChops.darker(alpha, img.getchannel("A"))
    return Image.merge("RGBA", (*channels, alpha))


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
