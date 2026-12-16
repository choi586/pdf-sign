# PDF 서명 도구 (PDF Sign)

회의록·참석자 명단 같은 기존 PDF에 여러 사람의 서명 이미지를 넣는 데스크톱 프로그램입니다.
왼쪽에서 서명을 드래그해 고르고, 오른쪽 PDF를 클릭하면 **왼쪽에서 보이던 크기 그대로** 들어갑니다.

- 인터넷·로그인 없이 이 컴퓨터 안에서만 동작합니다.
- 인증서 기반 전자서명이 아니라 서명 이미지를 넣는 도구입니다. 본인 확인을 대신하지 않습니다.
- 서명 당사자의 동의를 받은 서명만 사용하세요.

## 내려받기

| 컴퓨터 | 내려받기 |
| --- | --- |
| Windows 10/11 64비트 | [PDFSign.exe](https://github.com/choi586/pdf-sign/releases/latest/download/PDFSign.exe) — 받아서 더블클릭하면 실행됩니다. |
| Apple Silicon 맥 (M1 이후) | [PDFSign-mac.zip](https://github.com/choi586/pdf-sign/releases/latest/download/PDFSign-mac.zip) — 압축을 풀면 `PDFSign.app` 이 나옵니다. |

이전 버전은 [Releases](https://github.com/choi586/pdf-sign/releases) 에 있습니다.
새 버전으로 바꿔도 저장해 둔 서명 목록은 그대로 남습니다.

서명(코드 사이닝)이 없는 프로그램이라 처음 실행할 때 경고가 뜹니다.

- Windows: "Windows의 PC 보호" 창에서 **추가 정보 → 실행**.
- 맥: 앱을 우클릭 → **열기**. 막히면 시스템 설정 → 개인정보 보호 및 보안 → **그래도 열기**.

## 사용법

1. 오른쪽에 서명할 PDF를 끌어다 놓습니다(또는 **PDF 열기**, Ctrl+O).
2. 왼쪽에 서명이 있는 이미지나 PDF를 끌어다 놓습니다. 화면 캡처(Win+Shift+S)는 Ctrl+V로 붙여넣습니다.
3. 왼쪽에서 서명 부분을 드래그합니다. 마우스를 놓는 즉시 삽입 대기 상태가 됩니다.
4. 오른쪽 PDF에서 넣을 자리를 클릭합니다.
5. 다음 사람 서명도 3~4를 반복합니다. 왼쪽 화면은 그대로 유지됩니다.
6. **저장**(Ctrl+S)을 누르면 처음 연 PDF 파일에 그대로 저장됩니다.

넣은 서명은 끌어서 옮기고, 모서리를 끌어 크기를 바꾸고, Delete로 지울 수 있습니다.
자주 쓰는 서명은 **서명 목록에 저장**해 두었다가 **서명 목록**에서 눌러 바로 넣습니다.
**직접 서명**으로 마우스·손가락·펜 서명도 만들 수 있습니다.

| 단축키 | 기능 |
| --- | --- |
| Ctrl+O | 서명할 PDF 열기 |
| Ctrl+V | 캡처한 이미지를 왼쪽에 붙여넣기 |
| Ctrl+S / Ctrl+Shift+S | 저장 / 다른 이름으로 저장 |
| Ctrl+Z / Ctrl+Y | 실행 취소 / 다시 실행 |
| Ctrl+마우스 휠 | 확대·축소 |
| Delete | 선택한 서명 삭제 |
| Esc | 삽입 대기 취소 |
| 방향키 / Shift+방향키 | 선택한 서명을 조금 / 크게 이동 |

(맥에서는 Ctrl 대신 ⌘)

## 저장되는 데이터

- 서명 목록: Windows `%APPDATA%\PDFSign\PDFSign\signatures.db`, 맥 `~/Library/Application Support/PDFSign/PDFSign/`.
  프로그램을 업데이트해도 유지됩니다. 목록에서 ×로 지우면 파일에서도 지워집니다.
- 일회용 서명, 붙여넣은 캡처 이미지, 방명록 원본은 저장하지 않습니다.
- 왼쪽에 연 파일은 읽기만 하며 절대 고치지 않습니다.

## 구현 범위

명세서(노션 「Windows PDF 서명 도구 — 통합 개발 명세서 및 프롬프트」) 기준입니다.

구현됨
- 1단계 전체: 양쪽 PDF 열기, 이미지 끌어다 놓기·Ctrl+V, 영역 선택, 화면 표시 크기 일치, 흰색 배경 없애기, 클릭 삽입, 이동·크기 조절, 실행 취소, 안전한 덮어쓰기 저장(임시 파일 → 검증 → 교체), 오류 구분 안내.
- 2단계 전체: 서명 목록(검색·정렬·이름 바꾸기·× 즉시 삭제·삭제 취소), 일회용/등록 구분, 직접 서명, 마지막 서명 다시 사용.
- 3단계 일부: 고배율 화면 대응, EXE·맥 앱 자동 빌드.

아직 없음
- 지우개, 선택 영역 모서리 미세 조정(다시 드래그하면 됩니다), 왼쪽 PDF 연속 스크롤(페이지 넘김으로 봅니다), 삽입한 서명 회전.
- 서명 목록 암호화(Windows 데이터 보호), 공용 PC 잠금, 암호 백업·복원.
- 30절의 선택 기능(높이 통일, 여러 PDF 순차 작업, OCR, 도장 관리, 텍스트 입력, 인쇄).

## 검증 상태

자동 테스트(`tests/`)로 확인한 것
- 좌우 확대율 조합과 화면 배율 100/125/150/200%에서 왼쪽 표시 크기 = 오른쪽 삽입 크기.
- 회전(0/90/180/270)·크롭 박스가 있는 페이지에서 서명 위치와 방향.
- 같은 파일명으로 저장, 한글 경로, 텍스트·책갈피 유지, 반복 저장 시 중복 없음.
- 외부 변경·읽기 전용·손상·암호·편집 제한 PDF에서 원본 보호.
- 마우스 드래그 선택 → 클릭 삽입 → 연속 추출, 방향키·Delete·실행 취소, 서명 목록, 직접 서명.

빌드할 때 Windows·맥 각각에서 위 테스트와, 만들어진 실행 파일의 자체 점검(열기 → 추출 → 삽입 → 저장)을 돌립니다.

사람이 직접 확인해야 하는 것
- 실제 Windows에서 화면이 보이는 모습, 터치·전자펜 입력, Win+Shift+S 캡처 붙여넣기.
- 다른 PDF 뷰어(Acrobat, 브라우저)와 인쇄에서의 표시.
- 네트워크 드라이브·외장 저장장치.

## 개발

`v1.0.0` 처럼 `v`로 시작하는 태그를 올리면 Windows·맥 파일이 만들어져 Releases 에 올라갑니다.

```
python -m pip install -r requirements-dev.txt
python run.py                 # 실행
python -m pytest tests -q     # 테스트 (화면 없이: QT_QPA_PLATFORM=offscreen)
build_windows.bat             # Windows EXE 만들기
./build_mac.sh                # 맥 앱 만들기
```

구성: Python, PySide6(화면), PyMuPDF(PDF), Pillow(이미지), SQLite(서명 목록), PyInstaller(패키징).

| 파일 | 역할 |
| --- | --- |
| `pdfsign/coords.py` | 화면 픽셀 ↔ PDF 포인트 ↔ 이미지 픽셀 변환 |
| `pdfsign/imaging.py` | 흰색 배경 없애기, 여백 제거 |
| `pdfsign/pdfdoc.py` | PDF 열기, 서명 반영, 안전한 저장 |
| `pdfsign/store.py` | 서명 목록 저장소 |
| `pdfsign/source_view.py` | 왼쪽: 서명 가져오기 |
| `pdfsign/target_view.py` | 오른쪽: 서명할 문서 |
| `pdfsign/sig_list.py`, `draw_dialog.py` | 서명 목록, 직접 서명 |
| `pdfsign/main_window.py` | 메인 창 |

## 라이선스 유의

PyMuPDF는 AGPL-3.0(또는 Artifex 상용 라이선스), PySide6는 LGPL-3.0입니다.
이 프로그램을 조직 밖으로 배포하려면 AGPL 조건(소스 공개 등)을 따르거나 상용 라이선스가 필요합니다.
