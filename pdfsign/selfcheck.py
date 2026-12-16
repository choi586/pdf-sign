"""패키징된 실행 파일이 실제로 동작하는지 확인하는 자체 점검 (--self-check=결과파일)."""
from __future__ import annotations

import os
import tempfile
import traceback


def run(win, out_path: str) -> int:
    lines: list[str] = []
    code = 0
    try:
        import pymupdf
        from PIL import Image, ImageDraw
        from PySide6.QtCore import QPointF, QRectF

        tmp = tempfile.mkdtemp(prefix="pdfsign-check-")
        pdf = os.path.join(tmp, "점검 문서.pdf")
        doc = pymupdf.open()
        doc.new_page(width=595, height=842)
        doc.save(pdf)
        doc.close()
        img_path = os.path.join(tmp, "서명.png")
        img = Image.new("RGB", (800, 400), (250, 250, 246))
        ImageDraw.Draw(img).line([(200, 220), (320, 150), (430, 260), (600, 190)], fill=(20, 20, 20), width=8)
        img.save(img_path)

        assert win.open_target(pdf), "PDF 열기 실패"
        assert win.open_source(img_path), "이미지 열기 실패"
        win.source.set_zoom(0.8)
        win.target.set_zoom(1.5)
        win.source.select_rect(QRectF(150, 100, 500, 220))
        pend = win.target.pending
        assert pend is not None, "서명 추출 실패"
        item = win.target.place_at(win.target.pages[0].mapToScene(QPointF(300, 500)))
        assert item is not None, "서명 삽입 실패"
        assert abs(item.w * 1.5 - pend.screen_size[0]) < 1e-6, "화면 크기 불일치"
        assert win.save(), "저장 실패"
        check = pymupdf.open(pdf)
        assert len(check[0].get_image_info()) == 1, "저장된 PDF에 서명이 없음"
        check.close()
        win.target.set_document(None)
        lines.append("OK")
        lines.append(f"dpr={win.devicePixelRatioF()}")
    except Exception:
        code = 1
        lines.append("FAIL")
        lines.append(traceback.format_exc())
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return code
