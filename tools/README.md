# 문서·데이터 도구

**기존 생성기를 경로 인자 기반으로 정리. 문서 출력 검사와 서비스 성능 검증을 구분.**

## 설치

- Python 3.10 이상 사용. 문서 도구는 `python-docx`, Pillow 사용. PDF 후속 검사를 위해 `pypdf` 포함.
- Pretendard SemiBold 설치. 그림 생성 시 실제 TTF 파일 경로 필요.
- [로컬 원본 준비](../docs/LOCAL_SOURCES.md) 확인. Basekit 재생성에는 등록부에 기록된 원본 모두 필요.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/requirements-docs.txt
.venv/bin/python tools/check_documents.py
.venv/bin/python tools/check_documents.py --require-local-sources
.venv/bin/python tools/test_document_tools.py
```

- 첫 검사는 Git 문서·연결·기존 검토본 해시 확인. 누락 원본은 `local_sources: incomplete`로 별도 보고.
- 두 번째 검사는 로컬 원본 누락도 실패로 처리.
- 기존 시각 검토본과 파일 해시가 달라지면 실패. 새 문서 승인이나 전 페이지 시각 확인을 자동 대행하지 않음.

## 변경본 생성

저장소 루트에서 실행. 새 작업 폴더에 먼저 생성하고 기존본과 비교.

```sh
.venv/bin/python tools/build_service_plan.py \
  --output docs/_work/rebuild/INVESTMENT_NEWS_SERVICE_PLAN.docx
.venv/bin/python tools/build_basekit.py \
  --font "$PRETENDARD_FONT" \
  --output-dir docs/_work/rebuild/basekit
```

- `PRETENDARD_FONT`에는 개인 환경의 `Pretendard-SemiBold.ttf` 절대 경로 설정. 경로 자체는 Git에 저장하지 않음.
- 기획서는 Markdown·현재 그림을 입력으로 사용.
- Basekit은 `02_registry.json`과 생성기의 문서 템플릿을 입력으로 사용. 원본 해시 불일치 시 먼저 변경 검토.
- 기본 출력 경로를 사용하면 기존 배포용 파일을 덮어씀. 승인 전에는 위 별도 출력 경로 사용.
- 재생성된 `12_CONSISTENCY_REVIEW.md`에는 이전 수동 시각 확인 결과를 자동 승계하지 않음. 새 검토 후 기록 추가.
- DOCX ZIP 타임스탬프 등에 따라 파일 해시가 바뀔 수 있음. 내부 XML·이미지가 같아도 검토 기록의 해시를 무조건 교체하지 않음.

## PDF·페이지 렌더

아래 wrapper는 `--output_dir`, `--emit_pdf`를 지원하는 외부 `render_docx.py` 필요. 해당 렌더러와 변환 런타임은 이 저장소에 포함하지 않음.

```sh
.venv/bin/python tools/render_documents.py \
  docs/INVESTMENT_NEWS_SERVICE_PLAN.docx \
  docs/preliminary_v0.1/BK*.docx \
  --renderer "$DOCX_RENDERER" \
  --output-dir docs/_work/render-new
```

- 렌더러가 필요한 Python·변환 프로그램 환경에서 실행. 필요하면 `--fontconfig`로 글꼴 설정 파일 지정.
- Word·LibreOffice의 PDF 내보내기도 가능. 이 경우 별도로 페이지 이미지와 입력 해시 기록.
- 기존 출력이 있는 하위 폴더에는 덮어쓰지 않음. 새 폴더명 사용.
- 출력: 문서별 PDF·페이지 PNG·로그, 입력 SHA-256 포함 `manifest.json`.
- 모든 페이지에서 한글·표·잘림·빈 페이지·그림을 확인한 뒤 검토자·페이지·해시 기록. 자동 생성한 manifest는 시각 승인 아님.

## 데이터 집계

```sh
python3 tools/profile_competition_data.py \
  --aihub "$AIHUB_DATA_DIR" \
  --webis "$WEBIS_DATA_DIR" \
  --output data/profiles/local-audit.json
```

- Python 표준 라이브러리 사용. 대용량 전체 파일을 읽으므로 문서 검사 때 자동 실행하지 않음.
- 실제 입력 구조·집계 방법은 스크립트 확인. 원문 라벨 감사이며 의미 재판정·모델 추론이 아님.
- 결과의 기사 제목·본문 발췌·개인 경로는 로컬에 보존. 공유 집계는 이 필드를 제거한 별도 요약으로 작성.
