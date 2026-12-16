"""좌표·크기 변환 (화면 논리 픽셀 / PDF 포인트 / 이미지 픽셀).

용어
- 논리 픽셀: Windows 배율(125% 등)이 적용되기 전의 Qt 좌표 단위. 물리 픽셀과 다르다.
- 포인트: PDF 단위(1/72인치).
- 표시 좌표: 페이지 회전과 크롭 박스가 적용된, 화면에 보이는 그대로의 페이지 좌표.
"""
from __future__ import annotations

# 화면 배율을 알 수 없을 때 쓰는 기준(96dpi 논리 픽셀 -> 포인트)
CSS_PX_TO_PT = 72.0 / 96.0


def screen_to_points(w_px: float, h_px: float, px_per_pt: float) -> tuple[float, float]:
    """화면에서 보이는 크기(논리 픽셀)를 PDF 포인트 크기로 바꾼다.

    px_per_pt: 오른쪽 PDF가 1포인트를 몇 논리 픽셀로 그리고 있는지.
    예) 1포인트당 2픽셀이면 100x40픽셀 -> 50x20포인트.
    """
    if px_per_pt <= 0:
        raise ValueError("px_per_pt must be positive")
    return w_px / px_per_pt, h_px / px_per_pt


def trimmed_screen_size(
    w_px: float, h_px: float, full_size: tuple[int, int], bbox: tuple[int, int, int, int]
) -> tuple[float, float]:
    """여백을 잘라낸 뒤의 화면 크기. 획 크기는 그대로 두고 빈 공간만큼만 줄인다."""
    fw, fh = full_size
    if fw <= 0 or fh <= 0:
        return w_px, h_px
    x0, y0, x1, y1 = bbox
    return w_px * (x1 - x0) / fw, h_px * (y1 - y0) / fh


def fit_into_page(
    cx: float, cy: float, w: float, h: float, page_w: float, page_h: float
) -> tuple[float, float, float, float]:
    """중심점 (cx, cy), 크기 (w, h)의 사각형을 페이지 안에 들어오게 조정한다.

    페이지보다 크면 비율을 유지하며 줄이고, 가장자리를 넘으면 안쪽으로 민다.
    반환값은 (x, y, w, h) — 표시 좌표의 왼쪽 위 기준.
    """
    if w > page_w or h > page_h:
        k = min(page_w / w, page_h / h)
        w, h = w * k, h * k
    x = min(max(cx - w / 2, 0.0), page_w - w)
    y = min(max(cy - h / 2, 0.0), page_h - h)
    return x, y, w, h


def display_to_unrotated(
    x: float, y: float, w: float, h: float, rotation: int, unrot_w: float, unrot_h: float
) -> tuple[float, float, float, float]:
    """표시 좌표의 사각형을 회전 전(회전 0) 페이지 좌표의 사각형으로 바꾼다.

    unrot_w, unrot_h: 회전을 0으로 했을 때의 페이지(크롭 박스) 크기.
    """
    rotation %= 360

    def m(px: float, py: float) -> tuple[float, float]:
        if rotation == 90:
            return py, unrot_h - px
        if rotation == 180:
            return unrot_w - px, unrot_h - py
        if rotation == 270:
            return unrot_w - py, px
        return px, py

    ax, ay = m(x, y)
    bx, by = m(x + w, y + h)
    x0, x1 = sorted((ax, bx))
    y0, y1 = sorted((ay, by))
    return x0, y0, x1 - x0, y1 - y0
