# 데이터 준비

**원천 데이터는 Git에 포함하지 않음. 대회 지정본과 이용 조건을 확인한 뒤 로컬에 배치.**

- 대상: AI-Hub 「낚시성 기사 탐지 데이터」, Webis-Clickbait-17.
- 확보·원본 대조: [로컬 원본 안내](../docs/LOCAL_SOURCES.md).
- 과거 집계: [data_audit_summary.json](../docs/evidence/data_audit_summary.json).
- 분석 도구: [profile_competition_data.py](../tools/profile_competition_data.py). 입력 경로는 명령행 인자로 전달.
- 새 분석 결과는 `data/profiles/` 등에 저장. 기사 발췌·원문 경로가 포함되므로 Git 등록 금지.
- 원천 라벨을 현재 IG·SE·HCI 판정의 정답으로 바로 간주하지 않음. [정의 v2.0](../docs/preliminary_v0.1/CLICKBAIT_DEFINITION_AND_CRITERIA.md)과 대응 검토 필요.
- 과거 Training/Validation 사이 본문·쌍 중복 관찰 있음. 실제 평가셋 구성 시 중복·기사 계열 분리 재검증 필요.
