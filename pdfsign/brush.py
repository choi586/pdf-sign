"""펜 느낌의 붓: 손떨림을 줄이고, 빠르게 그으면 가늘어지고, 획 끝이 가늘게 빠진다."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPolygonF

SMOOTH_MS = 14.0      # 위치를 부드럽게 따라가는 시간(클수록 매끈하지만 늦게 따라온다)
WIDTH_MS = 45.0       # 굵기가 변하는 데 걸리는 시간
STEP = 1.5            # 곡선을 나누는 간격(논리 픽셀)
# (반지름에 더하는 값, 불투명도). 바깥일수록 옅게 겹쳐 잉크처럼 가장자리를 부드럽게 한다
LAYERS = ((0.55, 0.22), (0.2, 0.38), (-0.15, 0.72))


def speed_factor(v: float) -> float:
    """속도(논리 픽셀/ms)에 따른 굵기 배율. 천천히 1.4배, 빠르면 0.45배에 가까워진다."""
    return 0.45 + 0.95 / (1.0 + (max(v, 0.0) / 0.8) ** 1.3)


class Stroke:
    """획 하나. add 로 점을 넣고 finish 로 끝낸다."""

    def __init__(self, p: QPointF, t: float, color: QColor, width: float):
        self.color = QColor(color)
        self.width = width
        self._pts: list[tuple[float, float, float]] = [(p.x(), p.y(), width * 0.5)]
        self._raw = (p.x(), p.y())
        self._t = t
        self._v = 0.0
        self._r = width * 0.5
        self._done = False
        self._paths: list[QPainterPath] | None = None

    def add(self, p: QPointF, t: float) -> None:
        dt = min(max(t - self._t, 4.0), 60.0)  # 시각이 없거나 튀어도 안정적으로
        self._t = t
        dist = math.hypot(p.x() - self._raw[0], p.y() - self._raw[1])
        self._raw = (p.x(), p.y())
        self._v += (dist / dt - self._v) * (1 - math.exp(-dt / 30.0))
        target = self.width * 0.5 * speed_factor(self._v)
        self._r += (target - self._r) * (1 - math.exp(-dt / WIDTH_MS))
        k = 1 - math.exp(-dt / SMOOTH_MS)
        x, y, _ = self._pts[-1]
        nx, ny = x + (p.x() - x) * k, y + (p.y() - y) * k
        if math.hypot(nx - x, ny - y) >= 0.3:
            self._pts.append((nx, ny, self._r))
        self._paths = None

    def finish(self, p: QPointF, t: float) -> None:
        if len(self._pts) > 1 or p != QPointF(*self._raw):
            self.add(p, t)
            x, y, _ = self._pts[-1]
            if math.hypot(p.x() - x, p.y() - y) >= 0.3:
                self._pts.append((p.x(), p.y(), self._r))  # 손을 뗀 자리까지 잇는다
        self._done = True
        self._paths = None

    # ---- 모양 -------------------------------------------------------------
    def _samples(self) -> list[tuple[float, float, float]]:
        """점들을 곡선으로 이어 촘촘히 나누고, 양 끝을 가늘게 한다."""
        pts = self._pts
        if len(pts) == 1:
            return [pts[0]]
        out = [pts[0]]
        prev = pts[0]
        for i in range(1, len(pts)):
            c = pts[i]
            last = i == len(pts) - 1
            end = c if last else tuple((c[j] + pts[i + 1][j]) / 2 for j in range(3))
            length = math.hypot(c[0] - prev[0], c[1] - prev[1]) + math.hypot(end[0] - c[0], end[1] - c[1])
            n = max(int(length / STEP), 1)
            for s in range(1, n + 1):
                u = s / n
                a, b, d = (1 - u) ** 2, 2 * u * (1 - u), u * u
                out.append(tuple(a * prev[j] + b * c[j] + d * end[j] for j in range(3)))
            prev = end
        run = [0.0]
        for p, q in zip(out, out[1:]):
            run.append(run[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
        total = run[-1]
        head = min(self.width * 1.5, total * 0.25)
        tail = min(self.width * min(2.0 + self._v * 6.0, 8.0), total * 0.4)  # 빠르게 뗄수록 길게
        res = []
        for (x, y, r), at in zip(out, run):
            f = 1.0
            if head > 0 and at < head:
                f *= 0.6 + 0.4 * at / head
            if self._done and tail > 0 and total - at < tail:
                f *= 0.25 + 0.75 * (total - at) / tail
            res.append((x, y, max(r * f, 0.3)))
        return res

    def _build(self, grow: float, samples) -> QPainterPath:
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.WindingFill)

        def dot(s) -> None:
            r = max(s[2] + grow, 0.15)
            path.addEllipse(QPointF(s[0], s[1]), r, r)

        dot(samples[0])
        if len(samples) == 1:
            return path
        dot(samples[-1])
        dirs = []
        for p, q in zip(samples, samples[1:]):
            d = math.hypot(q[0] - p[0], q[1] - p[1])
            dirs.append(((q[0] - p[0]) / d, (q[1] - p[1]) / d) if d > 1e-6 else (dirs[-1] if dirs else (1.0, 0.0)))
        edges = []
        for i, s in enumerate(samples):
            a, b = dirs[max(i - 1, 0)], dirs[min(i, len(dirs) - 1)]
            dx, dy = a[0] + b[0], a[1] + b[1]
            m = math.hypot(dx, dy)
            if a[0] * b[0] + a[1] * b[1] < 0.8:
                dot(s)  # 급히 꺾이는 곳은 둥글게 메운다
            dx, dy = (dx / m, dy / m) if m > 1e-6 else b
            r = max(s[2] + grow, 0.15)
            edges.append((QPointF(s[0] - dy * r, s[1] + dx * r), QPointF(s[0] + dy * r, s[1] - dx * r)))
        for (l0, r0), (l1, r1) in zip(edges, edges[1:]):
            quad = [l0, l1, r1, r0]
            area = sum(quad[i].x() * quad[(i + 1) % 4].y() - quad[(i + 1) % 4].x() * quad[i].y() for i in range(4))
            if area < 0:
                quad.reverse()  # 원과 감기는 방향을 맞춰 겹친 곳이 비지 않게
            path.addPolygon(QPolygonF(quad))
            path.closeSubpath()
        return path

    def paint(self, painter: QPainter) -> None:
        if self._paths is None:
            samples = self._samples()
            if len(samples) == 1:  # 점만 찍은 경우
                x, y, _ = samples[0]
                samples = [(x, y, self.width * 0.6)]
            self._paths = [self._build(g, samples) for g, _ in LAYERS]
        painter.setPen(Qt.PenStyle.NoPen)
        for path, (_, opacity) in zip(self._paths, LAYERS):
            c = QColor(self.color)
            c.setAlphaF(opacity)
            painter.fillPath(path, c)
