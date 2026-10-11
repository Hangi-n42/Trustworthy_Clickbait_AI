# 예선 준비 문서

**현재 기획·판정 기준·작성 규칙·Basekit·연결표의 단일 관리 위치. 예선 계획과 실제 시험 결과를 구분.**

- 기준일: 2026-10-11. 폴더명은 기존 경로 유지 목적이며 중앙 등록부 버전은 v0.4.
- BK01~07 Word를 `basekit/`에 모두 보관. BK01 V1.4·BK02 V1.1 및 BK03~07 V1.1 공식 양식의 예선 계획서로 구성.
- 초기 사용자 시험은 전건 사전 승인. 자동 분기는 비공개 제한 시연에서 검증. 외부 자동 운영 미승인.
- 모델·사용자·감독·운영 시험 미실행. 문서 정리는 제출 승인·서비스 검증 완료와 별개.
- 최종 내부 점검: Word8개 총361쪽 출력과 텍스트 외 서식 보존, 연결36개, 예선 매트릭스 재계산 확인. [점검 목록·결과](12_CONSISTENCY_REVIEW.md#최종-패키지-점검--2026-10-11) 및 [검사 기록](../evidence/final_package_review_2026-10-11.json) 참조.

## 예선 제출 대상

- 공식 제출 범위: `basekit/`의 BK01·02 작성본과 BK03~07 계획서 Word7개, 별도 파이프라인 시각화 [PNG](11_PIPELINE.png). 근거: 대회 소개 수정본 p.10 및 진행 안내.
- 내부 검토·추적 자료: 기획서 MD·Word, 판정 기준, 작성 가이드, 등록부·연결표·매트릭스, 검증 계획·점검 기록. 매트릭스는 예선의 별도 필수 제출물로 표시하지 않는 원칙.
- 그림의 편집 원본: [SVG](11_PIPELINE.svg). 제출 창구의 파일명·용량·허용 형식은 업로드 전 확인.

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
- 현재 공유본의 내용·참조·해시는 [후속 문장 교정 기록](../evidence/basekit_persona_editorial_review_2026-10-11.json)과 [현재 문서 목록](../evidence/document_inventory_2026-10-04.json) 기준. [대표 위험 반영 기록](../evidence/risk_scenario_alignment_review_2026-10-11.json)을 비롯한 과거 기록은 당시 파일의 이력으로 유지.
- RISK-04의 생성·검사·사람 판단·공개 보류·철회·정정·재개를 같은 사례ID로 연결. [중앙 연결표 §12](02_TRACEABILITY.md#12-risk-04-대표-시나리오의-실행-연결)와 [검증 계획 §7](10_VALIDATION_PLAN.md#7-risk-04-대표-시나리오의-검증-명세)에 실행 명세·예정 증빙 정리.
- 가이드의 작성 당시 진행 상태보다 이 README의 현재 파일 현황 우선.
- 주최 측 양식·샘플·대회 자료·우수팀 PDF는 별도 로컬 자료. [원본 준비](../LOCAL_SOURCES.md) 참조.
- 삭제·교체 전 파일은 로컬 백업에 보존. 이번 문장 교정 전 원본은 `_work/basekit_persona_final_20261011/backups/`에 보관. 이전 커밋의 파일은 Git 이력에서 복구 가능.
- 과거 일괄 Basekit 생성기는 제거. 과거 초안으로 공식 Word를 덮어쓰거나 삭제한 Markdown을 재생성하지 않도록 조치.

## 제출 전 남은 작업

1. 제출 창구의 최신 파일명·용량·형식·기한과 표지 연락처 확인. 팀장 제공 마감은 10월11일23:59 KST, 실제 창구의 최신 공지와 대조 필요.
2. BK Word7개와 별도 그림의 팀장 최종 제출 확인. 현재 파일·해시 기준으로 선택.
3. 업로드 후 실제 접수 완료와 제출 파일 확인·기록. 이번 점검에서는 업로드·접수 미수행.

## 본선 실행 전 확인

- 실제 지원 유형·자료 적합성·권리·참여자 동의·평가 구성·담당자 가용 시간 확인과 설정 동결.
- 계획된 모델·사용자·감독·운영 시험16개 실행 및 결과·한계·재시험·승인 기록 확보.
- 실제 외부 자동 운영은 추가 평가·연동 책임 합의·잔여 위험 수용·팀장 승인 대상. 비공개 제한 시연의 기준을 외부 운영으로 자동 전용 금지.
