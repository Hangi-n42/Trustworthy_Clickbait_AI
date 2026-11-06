# 데이터 준비

**원천 데이터는 Git에 포함하지 않음. 대회 지정본과 이용 조건을 확인한 뒤 로컬에 배치.**

## 현재 로컬 보관 위치

2026-11-07에 같은 컴퓨터의 `TRAITHON/data/raw/`에서 원본 ZIP을 복사. 원본은 유지하고 압축 해제·내용 변경 없이 파일별 크기와 SHA-256 일치 확인.

| 데이터셋 | 프로젝트 내 경로 | 보관량 |
|---|---|---|
| AI-Hub 낚시성 기사 탐지 데이터 | `data/raw/aihub_71338/` | ZIP 168개, 2,600,832,464바이트. Training/Validation의 원천·라벨링 데이터 |
| Webis Clickbait Corpus 2017 | `data/raw/webis_clickbait17/clickbait17-train-170630.zip` | ZIP 1개, 937,094,590바이트 |

- 로컬 복사·검증 목록: `data/manifests/import-2026-11-07.json`. 파일별 상대 경로·크기·SHA-256 기록.
- 원본과 검증 목록은 기존 `.gitignore`의 `/data/*` 규칙으로 제외. 이 README만 Git 관리. 새 clone에는 데이터가 포함되지 않음.
- 위 검증은 복사본의 바이트 일치 확인. 데이터 전수 분석·라벨 검증·모델 시험 결과와 구분.
- Webis ZIP의 Media 이미지는 분석 입력에서 제외. 압축 해제·중간 결과는 `data/work/`, 분석 결과는 `data/profiles/` 등에 보관.

## 준비와 분석

- 대상: AI-Hub 「낚시성 기사 탐지 데이터」, Webis-Clickbait-17.
- 확보·원본 대조: [로컬 원본 안내](../docs/LOCAL_SOURCES.md).
- 과거 집계: [data_audit_summary.json](../docs/evidence/data_audit_summary.json).
- 분석 도구: [profile_competition_data.py](../tools/profile_competition_data.py). 입력 경로는 명령행 인자로 전달.
- 새 분석 결과는 `data/profiles/` 등에 저장. 기사 발췌·원문 경로가 포함되므로 Git 등록 금지.
- 원천 라벨을 현재 IG·SE·HCI 판정의 정답으로 바로 간주하지 않음. [정의 v2.0](../docs/preliminary_v0.1/CLICKBAIT_DEFINITION_AND_CRITERIA.md)과 대응 검토 필요.
- 과거 Training/Validation 사이 본문·쌍 중복 관찰 있음. 실제 평가셋 구성 시 중복·기사 계열 분리 재검증 필요.

## #9 첫 입력 준비

[2026-11-07 진행 기록](../docs/data/ISSUE_9_PROGRESS.md)에 재분석·로컬 초안·미확인·다음 순서 정리. `data/work/issue-9-2026-11-07/`에 기술3건과 중립 판정 제안8건·빈 사람 판정 양식 보관. 코드·원문 없는 기술 목록·검토 요청은 Draft PR #17과 #9 댓글로 게시. 권리·표시 문맥·첫 분량 및 수신 검토 미완료로 인계 수락/이슈 완료 상태는 아님. `private/`의 정답·출처 매핑은 중립 패킷과 분리.
