# CLUE 본선 팀 공유 문서

**먼저 실행 계획의 담당 작업·기한·완료 기준 확인. 불확실한 조건은 착수 점검표에서 확인 후 실행.**

- 기준일: 2026-10-15. 공식 제출 마감 **11/20 23:59**, 내부 접수 목표 **11/19**.
- 상태: 본선 착수·실행 계획 공유. 서비스 코드·실행 증빙 미보유, 서비스 시험16개 미실행.
- 시간 운영: 주당 고정 시간 배정 없음. 작업별 실제 소요·선행 조건·담당 수락으로 일정 조정.
- 수량 운영: 전체 분석→초기 검토→개발 확장→독립 평가. 기존20/60·88/68은 예선 이력, 현행 수량 미확정. 실행 계획 §2의 근거·승인·문서 동기화 절차 적용.

## 1. 먼저 읽을 문서

| 순서 | 문서 | 확인할 내용 |
|---|---|---|
| 1 | [본선 실행 계획](TEAM_EXECUTION_PLAN.md) | P0/P1/P2·54개 작업·담당·산출물·선행 조건·기한·완료 기준. §2 수량 절차·§4.1 이번 주 작업·§5 주차별 인계 |
| 2 | [착수 점검표](KICKOFF_CHECKLIST.md) | 확인된 사실·계획 가정·확인 필요·OPEN 담당·목표일·근거 |
| 3 | [디스코드 공지](DISCORD_ANNOUNCEMENT.md) | 팀방 공유용 핵심 요약. 상세 작업·정책은 원문 확인 |

- 이번 공유의 내용 원본: 실행 계획·착수 점검표. 공지는 두 문서의 요약이며 별도 정책 원본 아님.
- 공식 마감 외 작업일·신규 UI 배정은 잠정. 가용일·역량·실제 소요 확인 후 조정.

## 2. 역할별 참고 자료

| 담당 | 우선 참고 |
|---|---|
| 전원 | [기획서](../preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.md) · [판정 기준 v2.0](../preliminary_v0.1/CLICKBAIT_DEFINITION_AND_CRITERIA.md) · [파이프라인](../preliminary_v0.1/11_PIPELINE.md) |
| 이현기 | 실행 계획 FR-01·08·11·14, [BK01](../preliminary_v0.1/basekit/BK01_Impact.docx) · [BK02](../preliminary_v0.1/basekit/BK02_Risk.docx) · [BK03](../preliminary_v0.1/basekit/BK03_Transparency.docx) · [BK06](../preliminary_v0.1/basekit/BK06_Human_Oversight.docx) |
| 이민건 | FR-03·04·06·09·10·12, [BK04](../preliminary_v0.1/basekit/BK04_Data.docx) · [검증 계획](../preliminary_v0.1/10_VALIDATION_PLAN.md) · [매트릭스](../preliminary_v0.1/basekit/TRAITHON_TraceabilityMatrix_CLUE.xlsx) |
| 김현석 | FR-02·05·07·13, [BK05](../preliminary_v0.1/basekit/BK05_Model.docx) · [BK07](../preliminary_v0.1/basekit/BK07_Operation_Monitoring.docx) · [입출력·공개 계약](../preliminary_v0.1/11_PIPELINE.md) |

## 3. 문서·자료 관리 기준

- 기획·판정·BaseKit·매트릭스: 기존 `preliminary_v0.1` 단일 관리본 참조. 본선 폴더에 복사본 생성 금지.
- 정책·연결 기준: [등록부](../preliminary_v0.1/02_registry.json)·[연결표](../preliminary_v0.1/02_TRACEABILITY.md). 작성 방식: [공통 규칙](../preliminary_v0.1/BASEKIT_AUTHORING_GUIDE.md).
- 현재 자원·일정·수량 절차: 본선 실행 계획 적용. 예선 고정 시간·20/60 및 파생 수량은 현행 확정 기준 아님. 등록부 `CHG-20261015-SAMPLING-01`·영향 TEST 게이트 확인. 오탐/미탐·중대 오류·권한 기준의 자동 완화 금지.
- 최종 수량·종속 기준 승인 후 등록부·검증 계획·관련 BK·Matrix 동기화. 기존 Word는 예선 작성본, 동기화 전 본선 최종 평가 승인 불가. 수량 산정·실행 완료로 표시 금지.
- 변경 시 중앙 등록부→관련 BK·검증 계획·흐름도 동기화. 문서 검사 통과와 서비스 시험 통과 구분.
- 대회 원본·원천 데이터·참여자 자료는 Git 미포함. [로컬 원본 안내](../LOCAL_SOURCES.md) · [데이터 준비](../../data/README.md) 확인. clone만으로 확보되지 않는 자료의 별도 배치 필요.
- 착수 점검표의 로컬 주최 자료 링크는 로컬 준비 후 열람. GitHub에 원본이 없다는 사실을 출처 미확보·시험 완료로 해석 금지.
- 진행 공유: 작업ID·산출물 링크·상태·차단 원인·필요한 결정·다음 인계일. 실제 결과·실패·선택 근거·한계 누적.
