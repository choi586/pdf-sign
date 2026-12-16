"""펜 느낌의 붓.

획의 점을 모두 기억해 두고 앞뒤를 함께 보며 매끈하게 다듬은 뒤(커서보다 늦게 따라오지 않는다),
부드러운 점을 촘촘히 찍어 잉크를 쌓는다. 빠르게 그은 곳은 가늘고 옅고, 천천히 그은 곳은 굵고 진하다.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

INK = 0.80          # 획 전체의 진하기(겹쳐 그은 곳은 더 진해진다)
KNOT = 3.0          # 손떨림을 다듬기 전에 점을 고르는 간격(논리 픽셀)
SMOOTH_PASSES = 4
SPACING = 0.5       # 잉크 점을 찍는 간격(논리 픽셀)


def _slow(v: float) -> float:
    """속도(논리 픽셀/ms)를 0(빠름)~1(멈춤)로 바꾼다."""
    return 1.0 / (1.0 + (max(v, 0.0) / 0.9) ** 1.4)


@lru_cache(maxsize=512)
def _dab(radius10: int, rgb: int) -> QImage:
    """가장자리로 갈수록 옅어지는 잉크 점. radius10 은 장치 픽셀 반지름의 10배."""
    r = radius10 / 10.0
    size = int(math.ceil(r)) * 2 + 2
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    g = QRadialGradient(QPointF(size / 2, size / 2), r)
    c = QColor.fromRgb(rgb)
    for at, a in ((0.0, 1.0), (0.45, 0.95), (0.75, 0.5), (1.0, 0.0)):
        c.setAlphaF(a)
        g.setColorAt(at, c)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawEllipse(QPointF(size / 2, size / 2), r, r)
    p.end()
    return img


def _blur(vals: list, passes: int) -> list:
    """양 끝은 그대로 두고 이웃과 섞는다."""
    for _ in range(passes):
        if len(vals) < 3:
            break
        vals = [vals[0]] + [
            tuple((a[j] + 2 * b[j] + c[j]) / 4 for j in range(len(b)))
            for a, b, c in zip(vals, vals[1:], vals[2:])
        ] + [vals[-1]]
    return vals


class Stroke:
    """획 하나. add 로 점을 넣고 finish 로 끝낸다."""

    def __init__(self, p: QPointF, t: float, color: QColor, width: float):
        self.color = QColor(color)
        self.width = width
        self._raw: list[tuple[float, float, float]] = [(p.x(), p.y(), float(t))]
        self._done = False

    def add(self, p: QPointF, t: float) -> None:
        x, y, last = self._raw[-1]
        if math.hypot(p.x() - x, p.y() - y) < 0.01:
            return
        self._raw.append((p.x(), p.y(), last + min(max(t - last, 1.0), 200.0)))

    def finish(self, p: QPointF, t: float) -> None:
        paused = t - self._raw[-1][2] > 80  # 멈췄다가 뗐으면 끝을 길게 빼지 않는다
        self.add(p, t)
        self._flick = not paused
        self._done = True

    # ---- 모양 -------------------------------------------------------------
    def _knots(self) -> list[tuple[float, float, float]]:
        """(x, y, 속도). 일정 간격으로 고른 뒤 앞뒤를 함께 보며 다듬는다."""
        raw = self._raw
        pts = [raw[0]]
        for p, q in zip(raw, raw[1:]):
            # 점이 띄엄띄엄하면 사이를 채우고, 너무 촘촘하면 건너뛴다
            while True:
                d = math.hypot(q[0] - pts[-1][0], q[1] - pts[-1][1])
                if d < KNOT:
                    break
                u = KNOT / d
                a = pts[-1]
                pts.append(tuple(a[j] + (q[j] - a[j]) * u for j in range(3)))
        if math.hypot(raw[-1][0] - pts[-1][0], raw[-1][1] - pts[-1][1]) > 0.3:
            pts.append(raw[-1])
        speeds = [(math.hypot(q[0] - p[0], q[1] - p[1]) / max(q[2] - p[2], 0.5),) for p, q in zip(pts, pts[1:])]
        if not speeds:
            return [(pts[0][0], pts[0][1], 0.0)]
        speeds = _blur([speeds[0], *speeds], 12)
        xy = _blur([(x, y) for x, y, _ in pts], SMOOTH_PASSES)
        return [(x, y, v[0]) for (x, y), v in zip(xy, speeds)]

    def samples(self) -> list[tuple[float, float, float, float]]:
        """잉크 점 목록: (x, y, 반지름, 진하기)."""
        half = self.width / 2
        k = self._knots()
        if len(k) == 1:
            return [(k[0][0], k[0][1], half * 1.25, 0.9)]
        # 이웃 점의 중간을 지나는 곡선으로 잇는다
        line = [k[0]]
        prev = k[0]
        for i in range(1, len(k)):
            c = k[i]
            end = c if i == len(k) - 1 else tuple((c[j] + k[i + 1][j]) / 2 for j in range(3))
            n = max(math.ceil((math.dist(prev[:2], c[:2]) + math.dist(c[:2], end[:2])) / SPACING), 1)
            for s in range(1, n + 1):
                u = s / n
                a, b, d = (1 - u) ** 2, 2 * u * (1 - u), u * u
                line.append(tuple(a * prev[j] + b * c[j] + d * end[j] for j in range(3)))
            prev = end
        run = [0.0]
        for p, q in zip(line, line[1:]):
            run.append(run[-1] + math.dist(p[:2], q[:2]))
        total = run[-1]
        head = min(self.width * 2.0, total * 0.3)
        tail = 0.0
        if self._done:
            fast = 1.0 - _slow(line[-1][2])
            tail = min(self.width * (1.5 + 7.0 * fast * self._flick), total * 0.35)
        out = []
        for (x, y, v), at in zip(line, run):
            s = _slow(v)
            r = half * (0.52 + 0.76 * s)
            ink = 0.62 + 0.33 * s
            if at < head:
                r *= 0.65 + 0.35 * math.sin(at / head * math.pi / 2)
            if tail and total - at < tail:
                f = math.sin((total - at) / tail * math.pi / 2)
                r *= 0.4 + 0.6 * f
                ink *= 0.45 + 0.55 * f  # 펜이 종이에서 떨어지듯 옅어진다
            out.append((x, y, r, ink))
        return out

    def paint_layer(self, width: int, height: int, scale: float) -> QImage:
        """획만 그린 투명 이미지. width, height 는 장치 픽셀."""
        img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rgb = self.color.rgb()
        for x, y, r, ink in self.samples():
            soft = max((r + 0.45) * scale, 0.8)  # 번진 가장자리 몫
            dab = _dab(round(soft * 10), rgb)
            # 한 자리에 겹치는 점의 수를 감안해, 쌓였을 때 ink 만큼 진해지게 한다
            layers = max(1.3 * r / SPACING, 1.0)
            p.setOpacity(1.0 - (1.0 - ink) ** (1.0 / layers))
            s = dab.width()
            p.drawImage(QRectF(x * scale - s / 2, y * scale - s / 2, s, s), dab)
        p.end()
        return img
