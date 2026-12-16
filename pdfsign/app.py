"""프로그램 시작점."""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from . import APP_NAME


def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, "assets", name)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    QCoreApplication.setOrganizationName("PDFSign")
    QCoreApplication.setApplicationName("PDFSign")
    app = QApplication(argv)
    app.setApplicationDisplayName(APP_NAME)
    if sys.platform == "win32":
        app.setFont(QFont("Malgun Gothic", 10))
    icon = resource_path("icon.png")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    from .main_window import MainWindow

    win = MainWindow()
    win.show()
    for arg in argv[1:]:
        if arg.startswith("--self-check="):
            from .selfcheck import run

            app.processEvents()
            return run(win, arg.split("=", 1)[1])
    # 파일을 프로그램 아이콘에 끌어다 놓거나 "연결 프로그램"으로 연 경우
    for arg in argv[1:]:
        if arg.lower().endswith(".pdf") and os.path.exists(arg):
            win.open_target(arg)
            break
    return app.exec()
