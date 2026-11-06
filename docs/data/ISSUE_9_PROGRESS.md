# #9 데이터 준비 진행 기록

기준일: 2026-11-07 KST. 담당 이민건. **팀장 동의 조건의8건 Drive 업로드 완료 / 수신 확인·개인 판정 대기.**

현재 기준: [#8 인계 결정](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/8), [#9 데이터 입력](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/9), [#11 최초 독립 판정](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/11), [#13 후속 집계·설명 참조](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/13). GitHub의 11/05~07 결정이 과거 10월 착수 날짜보다 우선.

첫 단계의 실제 검토 요청 내용·코드 공유 순서는 [STEP_1_REVIEW_REQUEST.md](STEP_1_REVIEW_REQUEST.md)에 정리. 개발 연결용3건의 원문 없는 목록은 `docs/data/technical_selection_recipe.json`에 준비했으며, 독립 판정용8건의 목록은 Git 제외 경로에 유지.

게시 기록: [Draft PR #17](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/pull/17), [#9 첫 입력 검토 요청 댓글](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/9#issuecomment-6691087132). 사용자 승인 후 `alsrjs951` 계정으로 게시·재조회 확인. #9는 열린 상태. 개발자의 실제 로딩/수신 검증은 대기.

## 팀장 답변 반영 · 2026-11-07

- [팀장 답변](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/9#issuecomment-6691760707): 독자는 제목 전체만 본 조건으로 통일, 사람 판정자와 모델은 제목·전체 본문 확인. 초기8건 동의, 지정 Drive 업로드 요청.
- [기계 판독 결정 기록](INITIAL_REVIEW_DECISION_2026-11-07.json)에 원 화면 문맥 미확보와 시험용 조건을 구분. 이 답변을 추론/인용·외부 전송 권리나 최종 평가 승인으로 확대하지 않음.
- `data/work/issue-9-initial8-approved-context-v2/`에 같은8건의 제목·본문·위치·본문 해시를 유지한 `articles.jsonl`, 읽기용 `review_articles.txt`, `blank_judgments.jsonl`, 안내·결정·체크섬 목록 준비. ZIP은 같은 경로의 `.zip` 파일. 원천 정답·AI 출력·개인 판정 미포함, 사람 판정은 미작성.
- 새 문맥에서8건 전부 문맥 검증 충족. 추론 권리 미확인과 독립 판정 전 모델 사용 예약은 유지하여 모델 실행 검증은 계속 거부. 6개 파일의 ZIP 무결성과 Git 제외 확인.
- 연결된 Google Drive 계정에서는 지정 폴더 메타데이터404, 브라우저에서도 ‘액세스 권한 필요’ 확인. 사용자에게 접근 가능한 별도 학교 계정이 있음을 확인했으며 연결 변경 안내 중. 폴더가 비어 있다고 결론 내리지 않음. 실제 업로드·공유 권한 변경·인계 완료 미수행.

### 학교 계정 로그인 후 실제 업로드

- 사용자의 학교 계정 브라우저 로그인 완료 후 지정 폴더명·편집 권한 확인. 연결 도구는 기존 계정이어서 브라우저를 사용. Google Drive 플러그인 연결 계정 자체의 변경 완료를 주장하지 않음.
- [팀 공유 폴더](https://drive.google.com/drive/folders/1VcHEsMI22G624-fwzW2-f78TQZsZKirE)에 아래2개 파일 업로드하고 목록·‘항목2개 업로드 완료’를 확인.
  - `CLUE_초기검토_8건_v2_2026-11-07.zip` · 29,779바이트. 중립 기사 JSONL·읽기자료·빈 개인 판정·결정·체크섬 포함.
  - `CLUE_초기검토_8건_읽기자료_v2_2026-11-07.txt` · 29,493바이트. 같은8건의 전체 제목·본문·문단 위치와 독립 판정 안내.
- 기존 폴더는 일반 액세스 ‘제한됨’, 사용자3개 항목이며 현재 계정 편집 권한 확인. 공유 범위·권한 변경 없이 기존 폴더에 업로드. 실제 팀원별 열람·수락은 아직 미확인.
- 로컬 확인 기록: `data/work/issue-9-drive-delivery-v2/drive_upload_receipt.json`, 화면 `upload-confirmation.jpg`. 로컬 SHA-256·크기와 업로드 성공 UI를 기록했으며 서버 체크섬은 조회하지 않음.
- 원천 정답·AI 결과·개인 최초 판정은 업로드하지 않음. 사람 판정0건, #9 열린 상태 유지. ZIP 내부 `packet_manifest.json`의 업로드 미수행 값은 패키지 생성 당시 상태이며 실제 업로드 상태는 별도 확인 기록 기준.

### #11 개인 판정 준비

같은8건의 개인 작성 파일과 비공개 빈 기계 판독 사본을 `data/reviews/issue-11-alsrjs951-initial8-v2/`에 준비. 원본 기사 데이터 일치와 Git 제외 확인. [한 건씩 작성하는 안내](ISSUE_11_REVIEW_GUIDE.md)에 기록·보존 절차 정리. 기사별 AI 점수/해석은 생성하지 않았고 실제 사람 판정·제출은 아직0건.

```sh
python3.13 tools/finalize_initial_review_packet.py \
  --source data/work/issue-9-2026-11-07/independent \
  --decision docs/data/INITIAL_REVIEW_DECISION_2026-11-07.json \
  --output data/work/issue-9-initial8-approved-context-v2
```

기존 출력은 덮어쓰지 않음. 재현에는 새 출력 폴더 사용. 개인별 판정 파일은 서로의 최초본 제출 전 공유하지 않도록 별도 사본에서 작성.

## 이번에 확보한 결과

| 구분 | 실제 처리·관찰 |
|---|---|
| AI-Hub 원본 보관 | 원천·라벨 ZIP 168개, 2,600,832,464바이트. 이전 복사 단계에서 원본과 SHA-256 일치 확인 |
| AI-Hub 라벨 JSON | Training 586,741건·Validation 73,344건, 총 660,085건 재파싱. 파싱 오류 0건 |
| AI-Hub 원천 JSON | ZIP 내부 파일명 대조 범위. 원천 JSON 660,085건의 본문은 이번 전수 파싱 대상이 아님 |
| Webis | 지정 train ZIP 937,094,590바이트. instances/truth 각 19,538건, ID 누락·중복 0건. 이미지 미사용 |
| Webis 파일 대응 | ZIP 이름은 train, 내부 폴더 이름은 validation. 공식 레코드의 지정 train ZIP MD5와 실제 MD5 일치. 별도 validation 보류본을 가져와 사용한 결과가 아님 |
| 입력 부족 | Webis postText 빈값 54건. 기사 제목으로 조용히 대체하지 않고 후보에서 제외 |
| 과거 중복 재확인 | AI-Hub 유효 제목·본문 쌍의 Training/Validation 공유에 해당하는 Validation 22,017건. 두 Part를 합친 수치이며 같은 Part끼리는 P1 50건·P2 50건 |
| 기술 입력 초안 | AI-Hub P1·P2·Webis 각 1건, 총 3건. 사람이 투자 관련성을 확인한 상태는 아님 |
| 초기 독립 판정 | 한국어8건 시작 분량·제목 전체만 보는 독자 조건에 팀장 동의. 개별 주제 적합성·실제 판정/수신·평가 충분성은 미확인 |
| 용도 분리 | 기술 3그룹과 초기 판정 제안 8그룹의 정확 일치 연결 그룹 교집합 0. 나머지 552,559그룹은 미배정 후보 풀로 보존 |
| 신청·보유 확인 | 사용자 확인: 팀원 모두 각자 신청, 현재 로컬 원본은 민건님 본인 신청 자료. 신청 조건 문서는 별도 확인 필요 |
| 원문 없는 재구성 | 기술3건·독립 판정8건의 역할별 재구성 목록 준비. 로컬 원본에서 재생성한 두 파일이 초안과 바이트 단위 동일. 타 팀원의 실행 확인은 미수행 |

Webis 지정 ZIP의 MD5: `8f074f3f035393b81a559bfc8bd9a467`. [공식 파일 목록](https://zenodo.org/records/5530410)과 일치. 전체 코퍼스 규모와 이번에 보유·분석한 배포본의 크기는 구분.

그룹은 공백 정규화한 원래 본문·실제 가공 본문을 잇는 연결 성분으로 구성. 문장 일부가 겹치는 유사 기사·동일 사건 계열까지 확인한 것은 아님. 미배정 풀을 최종 평가셋·사용자셋으로 승인한 것도 아님.

## 실제 로컬 파일

아래 경로는 Git에서 제외되어 새 clone에 포함되지 않음. 원문·정답을 Git/이슈에 첨부하지 않는 #8·#9의 기준 적용.

| 경로 | 용도·열람 범위 |
|---|---|
| `data/profiles/issue-9-2026-11-07/corpus-audit.json` | 재분석 원기록. 기사 제목 예시가 포함되어 일반 요약으로 그대로 공유 금지 |
| `data/work/issue-9-2026-11-07/summary.json` | 입력 준비량·미확인·그룹 분리 요약 |
| `data/work/issue-9-2026-11-07/technical/inputs.pending.jsonl` | 개발자 연결용 3건. 권리·문맥 미확정으로 실행 불가 초안 |
| `data/work/issue-9-2026-11-07/independent/articles.pending.jsonl` | 같은 중립 기사 8건. 최초 판정 전 모델 전송 예약 차단 |
| `data/work/issue-9-2026-11-07/independent/articles.pending.md` | 사람이 읽는 전체 본문·문단 위치 사본. 판정 시작 전 조건 확인 |
| `data/work/issue-9-2026-11-07/independent/blank_judgments.jsonl` | 8건×3축 빈 판정 양식. not_started와 null·0 구분 |
| `data/work/issue-9-2026-11-07/technical/selection.recipe.json` | 개발자용 원문 없는 재구성 목록. 각자의 원본 ZIP에서 기술3건 생성 |
| `data/work/issue-9-2026-11-07/independent/selection.recipe.json` | 판정 준비용 원문 없는 목록. 두 최초 판정 제출 전 모델 담당자에게 공유하지 않음 |
| `data/work/issue-9-2026-11-07/private/` | 원천 라벨·출처 파일명·선정 계보·그룹 DB. 중립 패킷에 동봉 금지 |
| `data/work/issue-9-2026-11-07/validation.json` | 개발자의 실제 검증 함수로 확인한 예상 거부 결과 |
| `data/work/issue-9-2026-11-07/run_provenance.json` | 실행 코드 사본·후속 메타데이터 보완·원본 목록 연결 |

로컬 디렉터리 권한은 현재 OS 사용자 기준. 서로 다른 팀원의 Drive 권한·독립 접근이 검증된 상태는 아님. `private/`를 포함한 전체 작업 폴더를 한 번에 공유하지 않음.

## 완료 기준별 상태

| #9 기준 | 상태 | 확보 근거·남은 일 |
|---|---|---|
| C1 배포본·권리 | 부분 | 원본·배포본 대응·팀원 각자 신청·본인 신청 원본 확인. 신청 조건 문서와 추론/인용/클라우드 공유의 용도별 근거 대조는 미완료 |
| C2 전체 현황 | 부분 | 보유 라벨 JSON·Webis 전수 파싱, 원천 ZIP 파일명 대조. 원천 JSON 본문·의미 품질·유사 기사 계열 전수 검증은 미수행 |
| C3 첫 기술 입력 | 준비/수신 검토 대기 | 3건과 코드포인트 문단 위치 준비. 실제 문맥·권리 확정, 김현석의 로딩·스키마 수락 필요 |
| C4 동일 중립 패킷 | 업로드/실제 수령 확인 대기 | 팀장 동의 조건의 동일8건을 지정 Drive에 업로드. 두 사람의 실제 열람·각자 최초 판정 파일 접근 분리는 미확인 |
| C5 분량·후보 분리 | 첫8건 동의/추가 검증 필요 | N_initial=8 시작 동의 확보. 기술 그룹과 분리, 미배정 후보 보존. 주제/경계·불가 유형 포괄과 소요 충분성·최종 평가/사용자 예약 설계는 미검증 |
| C6 한계·후속 | 기록 완료/해결 전 | 아래 순서로 미확인 보완. 필수 조건 충족·검토자 확인 전 #9를 닫지 않음 |

## 다음 순서

1. **사용 조건:** 각자 신청·본인 원본 확인은 기록 완료. 신청 시 동의한 용도별 조건을 대조. 로컬 추론, 내부 원문 열람·인용, Drive 업로드, 외부 API, 시연·제출을 구분. 원문 없는 목록과 각자 원본의 재구성 방식을 우선 제안. [RIGHTS_CHECK.md](RIGHTS_CHECK.md) 참조.
2. **표시 문맥·첫 분량 합의:** 원래 뉴스 화면의 소개·잘림은 미확보. 원 화면을 확인하거나, ‘전체 제목·소개 없음·잘림 없음’의 별도 시험 화면을 팀장이 승인. 실제 소개 부재로 소급 기록하지 않음. 초기 8건의 투자 주제 적합성·소요·미포괄을 사람 확인 후 분량 승인.
3. **형식 대조:** 개발자 계약의 case_id·source_group_id·본문 해시·코드포인트 문단 위치를 확인. 승인된 메타데이터로 새 버전 생성 후 검증. 초안의 null 권리를 true로 일괄 치환하지 않음.
4. **실제 인계:** 허용된 접근 제한 Drive에 필요한 패킷만 공유. 김현석의 읽기/파싱과 두 판정자의 동일 자료 수령·정답 비노출 확인. GitHub 인계 코멘트에 실제 링크·버전·미충족을 기록.
5. **#11 사람 판정:** 조건 충족 후 민건님 본인이 원문을 읽고 IG·SE·HCI·인용·위치·이유·소요를 기록. AI가 작성한 점수/근거를 사람의 최초 독립 판정으로 사용하지 않음. 두 최초본 제출까지 AI·상대 결과 미열람.
6. **#13 후속:** 두 최초본 제출 후 이견 대조. 별도로 고정 생성 설명의 오류 참조 작성. 자동 검사 결과 미열람 조건은 유지.

## 재현

Python 3.11 이상. 원문 내용과 정답은 터미널에 출력하지 않음. 새 출력 폴더 사용.

```sh
python3.13 tools/profile_competition_data.py \
  --aihub data/raw/aihub_71338 --webis data/raw/webis_clickbait17 \
  --output data/profiles/issue-9-recheck/corpus-audit.json
python3.13 tools/prepare_data_handoff.py \
  --aihub data/raw/aihub_71338 --webis data/raw/webis_clickbait17 \
  --output data/work/issue-9-recheck
python3.13 tools/test_data_handoff.py
```

개발자용 첫 입력을 각자의 원본에서 재구성하는 명령. 목록에는 기사 텍스트·정답·원천 파일명이 없음. 지정 ZIP 버전이 다르거나 입력 해시가 일치하지 않으면 중단. 같은 로컬 원본을 사용한 준비자의 재구성만 확인했으며 타 팀원의 수락을 대신하지 않음.

```sh
python3.13 tools/reconstruct_data_handoff.py \
  --recipe data/work/issue-9-2026-11-07/technical/selection.recipe.json \
  --aihub data/raw/aihub_71338 --webis data/raw/webis_clickbait17 \
  --output data/work/issue-9-recipient-check
```

독립 판정 준비자는 별도 `independent/selection.recipe.json`을 사용. 개발자에게 이 목록·8건의 텍스트를 먼저 노출하지 않음. 재구성 결과는 계속 권리/문맥 미확정 초안이며 실행 허용값·원 화면 문맥을 만들어내지 않음.

개발자 계약 대조: `feat/clue-model-pipeline`의 `src/clue/contracts.py`, Git blob `a44aa37173c7a9ec8a52648590319c9156f3d32d`. 허용되지 않은 필드 추가 없이 전달. 기술 3건은 문맥/추론 권리, 독립 판정 8건은 추가로 모델 사용 예약 경계가 의도적으로 미충족. 따라서 현재 모델 검증 실패를 데이터 오류를 숨겨 통과시킨 것으로 보고하지 않음.

새 코드·합성 테스트·이 입력 검증은 모델 정확도·사용자 효과·서비스 시험16개의 통과 증거가 아님. GitHub 코드·검토 요청 게시와 지정 Drive 중립8건 업로드 수행. 모델 호출·개인 판정 작성·팀원 수신 수락·이슈 종료는 미수행.
