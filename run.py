"""PyInstaller 및 직접 실행용 시작 파일."""
import sys

from pdfsign.app import main

if __name__ == "__main__":
    sys.exit(main())
