# 예선 준비 문서

**현재 기획·판정 기준·작성 규칙·Basekit·연결표의 단일 관리 위치. 예선 계획과 실제 시험 결과를 구분.**

- 기준일: 2026-10-06. 폴더명은 기존 경로 유지 목적이며 중앙 등록부 버전은 v0.4.
- BK01~07 Word를 `basekit/`에 모두 보관. BK01 V1.4·BK02 V1.1 및 BK03~07 V1.1 공식 양식의 예선 계획서로 구성.
- 초기 사용자 시험은 전건 사전 승인. 자동 분기는 비공개 제한 시연에서 검증. 외부 자동 운영 미승인.
- 모델·사용자·감독·운영 시험 미실행. 문서 정리는 제출 승인·서비스 검증 완료와 별개.

## 읽는 순서

1. [서비스 기획서](INVESTMENT_NEWS_SERVICE_PLAN.md) · [Word](INVESTMENT_NEWS_SERVICE_PLAN.docx).
2. [클릭베이트 정의와 판정 기준](CLICKBAIT_DEFINITION_AND_CRITERIA.md).
3. [Basekit 공통 작성 규칙](BASEKIT_AUTHORING_GUIDE.md).
4. [BK01 영향평가](basekit/BK01_Impact.docx) · [BK02 위험관리](basekit/BK02_Risk.docx).
5. [대응표](01_BASEKIT_MAPPING.md) · [중앙 연결표](02_TRACEABILITY.md) · [추적성 매트릭스](basekit/TRAITHON_TraceabilityMatrix_CLUE.xlsx).
6. [검증 계획](10_VALIDATION_PLAN.md) · [파이프라인 설명](11_PIPELINE.md) · [일관성 점검 이력](12_CONSISTENCY_REVIEW.md).

## 현재 파일과 과거 자료

| 구분 | 위치와 상태 |
|---|---|
| 기획서 MD | 내용 원본. 이 폴더에서 수정 |
| 기획서 Word | 열람·배포용 출력. MD 변경 후 재생성·시각 검토 필요 |
| 판정 기준·공통 작성 규칙 | 이 폴더의 MD가 관리 원본 |
| BK01·BK02 Word | `basekit/`의 최신 공식 작성본. Markdown 사본 미관리 |
| 추적성 매트릭스 | `basekit/TRAITHON_TraceabilityMatrix_CLUE.xlsx` |
| BK03~07 Word | `basekit/`의 V1.1 공식 양식 예선 계획서. 실행 결과 미기재 |
| 현재 아키텍처·흐름도 | [설계·통제 배치](11_PIPELINE.md) · [PNG](11_PIPELINE.png) · [SVG](11_PIPELINE.svg). v0.4 설계, 실행 미검증 |
| 문서 검사 기록 | [evidence](../evidence/README.md). 당시 파일·범위에 한정 |

## Basekit 문서 바로가기

| 문서 | 현재 보유 버전과 상태 |
|---|---|
| [BK01 영향평가](basekit/BK01_Impact.docx) | V1.4 공식 작성본 |
| [BK02 위험관리](basekit/BK02_Risk.docx) | V1.1 공식 작성본 |
| [BK03 투명성](basekit/BK03_Transparency.docx) | V1.1 예선 계획서 |
| [BK04 데이터](basekit/BK04_Data.docx) | V1.1 예선 계획서 |
| [BK05 모델](basekit/BK05_Model.docx) | V1.1 예선 계획서 |
| [BK06 인간 감독](basekit/BK06_Human_Oversight.docx) | V1.1 예선 계획서 |
| [BK07 운영·모니터링](basekit/BK07_Operation_Monitoring.docx) | V1.1 예선 계획서 |

- 작성 완료 여부와 관계없이 각 BK의 현재 보유 최신 Word를 `basekit/`에 유지. 새 버전으로 대체되기 전에는 보관 폴더로 이동하지 않음.
- BK03~07은 중앙 v0.4·최신 기획·BK01·BK02를 기준으로 공식 양식에 상세 계획 반영. 예전 Markdown 백업은 과거 이력.

## 변경 관리

- 기획·정의·작성 규칙의 중복 사본을 다른 폴더에 만들지 않도록 관리.
- 영향·위험·통제·시험 연결은 [02_registry.json](02_registry.json) 기준. 문서 변경 시 연결표·시험·담당 문서 함께 검토.
- 로컬 `Basekit v1.1`의 작성본은 이번에 복사한 기준 파일. 앞으로는 이 폴더의 Word를 공유 기준으로 사용하고, 외부 검토본을 받으면 대조 후 교체. 두 위치에서 독립 수정 금지.
- BK03~07 현재 공유본의 내용·참조·해시는 2026-10-06 검토 기록 기준. 과거 검토 기록은 당시 파일의 이력으로 유지.
- 가이드의 작성 당시 진행 상태보다 이 README의 현재 파일 현황 우선.
- 주최 측 양식·샘플·대회 자료·우수팀 PDF는 별도 로컬 자료. [원본 준비](../LOCAL_SOURCES.md) 참조.
- 삭제·교체 전 파일은 프로젝트 밖 로컬 백업에 보존. 이전 커밋의 파일은 Git 이력에서 복구 가능.
- 과거 일괄 Basekit 생성기는 제거. 과거 초안으로 공식 Word를 덮어쓰거나 삭제한 Markdown을 재생성하지 않도록 조치.

## 제출 전 남은 작업

- BK03~07 계획서를 포함한 전체 제출 패키지의 팀장 최종 확인. 본선 실행 전 데이터·모델·참여자 동의·설정 동결.
- v0.4 아키텍처·위험별 통제 위치·실패 경로를 제출용 그림과 대조. 과거 v0.2 이미지는 보관 자료로만 사용.
- 실제 지원 유형·권리·참여자 동의·평가 구성·담당자 가용 시간의 실행 전 확인.
- 전체 제출물의 내용·형식·기한 최종 대조. 실제 시험 결과와 운영 승인 확보는 별도 단계.
- [출처 목록](13_SOURCE_INDEX.md)의 현재 기준과 [검토 파일 목록](../evidence/document_inventory_2026-10-04.json)의 파일 해시 확인. 과거 검사 기록의 해시는 당시 이력으로 보존.
