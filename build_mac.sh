#!/bin/sh
# 맥에서 PDFSign.app 만들기 (결과: dist/PDFSign.app)
set -e
python3 -m pip install -r requirements-dev.txt
python3 -m PyInstaller --noconfirm --clean --windowed --name PDFSign \
  --icon assets/icon.icns --add-data "assets/icon.png:assets" \
  --exclude-module tkinter --exclude-module numpy run.py
echo "완료: dist/PDFSign.app"
