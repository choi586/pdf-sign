@echo off
rem Windows에서 PDFSign.exe 만들기 (결과: dist\PDFSign.exe)
python -m pip install -r requirements-dev.txt || exit /b 1
python -m PyInstaller --noconfirm --clean --onefile --windowed --name PDFSign ^
  --icon assets\icon.ico --add-data "assets\icon.png;assets" ^
  --exclude-module tkinter --exclude-module numpy run.py || exit /b 1
echo.
echo 완료: dist\PDFSign.exe
