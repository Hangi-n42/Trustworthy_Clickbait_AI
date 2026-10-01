# 예선 준비 패키지 v0.2

**중앙 연결표를 기준으로 BK01~07 초안과 본선 검증 계획 작성. 실제 시험과 증빙 수집은 아직 수행하지 않음.**

- 등록: 영향 12개(피해 10개, 편익 가설 2개), 위험 12개, 통제 13개, 시험·예정 증빙 각 16개.
- 상세 검토: 오해·과잉 확신, 정상 기사 회피, 평판 피해, 검토자 과부하, 정정 실패의 5개 영향.
- 기준: 2026-10-01 기획서와 클릭베이트 정의 v2.0. 폴더명 preliminary_v0.1은 기존 링크 호환을 위해 유지하며 문서·등록부 버전은 v0.2.
- 공개 원칙: 내부 전건 검수 → 초기 사용자 공개 전건 사전 승인 → 기준 고정·별도 평가·팀장 전환 승인 → 승인 범위 자동 표시·무작위 사후 검수.
- 경계·해석 충돌은 사전 보류·사람 검토. 입력·근거 미확보는 보완 전, 지원 범위 밖은 팀장 범위 변경 전 미공개. 원문 경로 유지.
- 정책 확정은 실제 자동 운영 개시가 아님. 임계값·검수 비율/주기·실명·지원 유형·실행 증빙은 후속 확정·검증 대상.

## 읽는 순서

1. [기획서와 Basekit 대응표](01_BASEKIT_MAPPING.md): 기존 내용, 추가 결정, 추가 검증.
2. [중앙 연결표](02_TRACEABILITY.md): 전체 영향, 선정 이유, 영향→위험→통제→시험→증빙 계획.
3. BK01 영향평가·BK02 위험관리: 피해 경로, 평가 근거, 역할, 수용·중지 조건.
4. BK03~07: 투명성·데이터·모델·인간 감독·운영의 통제와 실행 계획.
5. [본선 검증 계획](10_VALIDATION_PLAN.md), [파이프라인](11_PIPELINE.md), [일관성 점검](12_CONSISTENCY_REVIEW.md).

## 7개 문서

| 문서 | Markdown | Word |
|---|---|---|
| BK01 영향평가 | [BK01_Impact.md](BK01_Impact.md) | [BK01_Impact.docx](BK01_Impact.docx) |
| BK02 위험관리 | [BK02_Risk.md](BK02_Risk.md) | [BK02_Risk.docx](BK02_Risk.docx) |
| BK03 투명성 | [BK03_Transparency.md](BK03_Transparency.md) | [BK03_Transparency.docx](BK03_Transparency.docx) |
| BK04 데이터 | [BK04_Data.md](BK04_Data.md) | [BK04_Data.docx](BK04_Data.docx) |
| BK05 모델 | [BK05_Model.md](BK05_Model.md) | [BK05_Model.docx](BK05_Model.docx) |
| BK06 인간 감독 | [BK06_Human_Oversight.md](BK06_Human_Oversight.md) | [BK06_Human_Oversight.docx](BK06_Human_Oversight.docx) |
| BK07 운영 및 모니터링 | [BK07_Operation_Monitoring.md](BK07_Operation_Monitoring.md) | [BK07_Operation_Monitoring.docx](BK07_Operation_Monitoring.docx) |

## 지금 결정할 것

- 역할별 실명·대체자 지정.
- 제공 데이터에서 목적 관련 주제·표현·라벨의 적합성 감사.
- 독립 평가 전 표본 수·오류 한도·검토 및 정정 시간 기준 동결.
- 외부 API·변형 데이터·사용자 시험 허용 범위와 공식 연결 규칙 확인.
- 권리·개인정보·연동 화면 통제 가능성 확인.

## 유지관리

- 중앙 데이터: [02_registry.json](02_registry.json). 이후 변경은 이 파일을 먼저 갱신하고 연결표·영역 문서를 재생성.
- 생성기: [tools/build_basekit.py](../../tools/build_basekit.py). 중앙 등록부를 읽어 문서·Word·흐름도 재생성. 설명 문구 변경은 해당 영역 템플릿도 갱신. 이전 기본값을 새로 만드는 경로는 제거.
- 변경 기록: CHG-20261001-01. 이전 파일은 Git 외부 로컬 백업에 보존. [저장소 관리](../REPOSITORY_GUIDE.md) 참조.
- 새 위험·한계 발견 시 영향·위험 등록 → 통제·시험 연결 → 담당 BK → 흐름도 → 일관성 점검 순서로 갱신.
- 근거 파일과 해시: [출처 목록](13_SOURCE_INDEX.md). 기존 기획서와 원본 Basekit 보존.
- Basekit Part A 항목에 대응하는 별도 초안이며 공식 원본 양식을 직접 채운 파일은 아님. 최종 제출 형식과 공식 규칙 적합성은 미확인.
- `_work`는 Git에서 제외한 임시 렌더·실행 기록. 공유 검사 기록은 [docs/evidence](../evidence/README.md), 재현 도구는 [tools](../../tools/README.md)에서 관리. 서비스 시험 결과와 구분.
