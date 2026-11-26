# 문서와 데이터 도구

**현재 문서의 경로·본문·연결·기존 검토 해시를 검사. 서비스 성능과 운영 안전성을 검증하는 도구는 아님.**

## 설치와 검사

- Python 3.10 이상. 문서 관련 의존성은 `requirements-docs.txt` 사용.
- 현재 문서 위치: `docs/preliminary_v0.1/`. Basekit Word 위치: `basekit/`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r tools/requirements-docs.txt
.venv/bin/python tools/check_documents.py
.venv/bin/python tools/check_documents.py --require-local-sources
.venv/bin/python tools/test_document_tools.py
```

- 기본 검사: ID·참조·담당·현행 출처 해시, 관리 문서 목록, 기획서 MD와 Word 본문, 현재 Markdown 링크 확인.
- Word는 기존 검토 기록과 현재 파일 해시 대조. 새 페이지 시각 검사나 제출 승인 자동 대행 없음.
- Git에 없는 로컬 원본은 `local_sources: incomplete`로 보고. `--require-local-sources`는 누락도 실패 처리.
- 현재 등록부에 명시적으로 갱신된 경로는 현재 해시 적용. 과거 원본 목록의 같은 경로·이전 해시는 이력으로 보존.
- 의도적인 잘못된 ID·기획 변경·Word 변조·깨진 링크를 넣어 검사가 실패하는지 별도 확인.

## 기획서 Word 생성

원본은 [기획서 MD](../docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.md). 새 작업 폴더에 출력한 뒤 비교·검토.

```sh
.venv/bin/python tools/build_service_plan.py \
  --output docs/preliminary_v0.1/_work/rebuild/INVESTMENT_NEWS_SERVICE_PLAN.docx
```

- Pretendard SemiBold 설치 필요. 새 출력은 시각 검토 후 현행 Word와 교체.
- 기본 출력 위치는 현행 기획서 Word. 검토 전에는 위 별도 출력 경로 사용.
- **BK01~07 공식 Word는 직접 편집.** 과거 v0.2 Basekit 생성기는 제거했으며 Git 이력에서만 복구 가능. 현재 문서를 재생성하는 도구로 사용 금지.

## PDF와 페이지 렌더

외부 `render_docx.py`와 해당 변환 런타임 필요. 이 저장소에는 렌더러 미포함.

```sh
.venv/bin/python tools/render_documents.py \
  docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.docx \
  docs/preliminary_v0.1/basekit/BK*.docx \
  --renderer "$DOCX_RENDERER" \
  --output-dir docs/preliminary_v0.1/_work/render-new
```

- 필요한 경우 `--fontconfig`로 한글 글꼴 설정 지정.
- 출력: PDF·페이지 PNG·로그·입력 해시. 전 페이지 검토 후 기록 작성.
- 새 해시만 기록하여 이전 시각 승인을 승계하지 않도록 주의.

## 데이터 집계

```sh
python3 tools/profile_competition_data.py \
  --aihub "$AIHUB_DATA_DIR" \
  --webis "$WEBIS_DATA_DIR" \
  --output data/profiles/local-audit.json
```

- [로컬 원본 준비](../docs/LOCAL_SOURCES.md) 후 실행. 대용량 전체 읽기를 포함하므로 문서 검사 때 자동 실행하지 않음.
- 원문 라벨 감사이며 의미 재판정·모델 추론이 아님.
- 기사 발췌·개인 경로를 포함한 결과는 로컬 보존. 공유 시 별도 집계 사용.

## #9 정답 없는 입력 준비

`prepare_data_handoff.py`는 Python 3.11 이상·표준 라이브러리만 사용. 원천 라벨/계보는 별도 private 목록에 두고, P1·P2·Webis의 기술 입력과 사람 독립 판정 제안본을 구분. 새 출력 폴더에만 작성하며 추론·권리 승인·공유를 수행하지 않음.

```sh
python3.13 tools/prepare_data_handoff.py \
  --aihub data/raw/aihub_71338 --webis data/raw/webis_clickbait17 \
  --output data/work/issue-9-recheck
python3.13 tools/test_data_handoff.py
```

- [현재 결과·재현·다음 순서](../docs/data/ISSUE_9_PROGRESS.md), [사용 조건 확인](../docs/data/RIGHTS_CHECK.md).
- 미확인 권리와 실제 표시 문맥은 미확인으로 유지하므로 입력 초안은 모델 실행 검증에서 거부됨. 빈 사람 판정을 AI로 채우지 않음.
- 전체 작업 폴더에는 정답·기사 원문이 포함됨. Git에 넣거나 그대로 팀 공유하지 않고, 확인된 용도·권한의 중립 패킷만 별도 인계.
- `reconstruct_data_handoff.py`는 원문 없는 역할별 `selection.recipe.json`과 각자 신청한 원본 ZIP으로 같은 입력을 재생성. ZIP·입력 해시 불일치, 권리/문맥을 임의 승인하는 목록은 거부. 실제 사용 권리·수신자의 실행 수락을 인증하는 도구는 아님. 명령은 위 진행 기록 참조.
- `finalize_initial_review_packet.py`는 기록된 팀장의 초기8건·독자 제목 전체 조건을 같은8건에 적용하고 읽기용 본문·빈 개인 판정·JSONL·체크섬의 로컬 ZIP 생성. 원문 본문/제목/위치와 모델 사용 예약·미확인 권리를 유지하며, 작성된 사람 판정 덮어쓰기 거부. 결정 기록과 명령은 위 진행 기록 참조. 업로드는 별도 동작.
