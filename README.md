# Trustworthy Clickbait AI

**개인 투자자가 뉴스 제목의 주장과 본문 근거·조건을 함께 확인하도록 돕는 AI 기능을 기획하고 검증하는 프로젝트.**

- 연동 대상: 일반 뉴스 서비스·API.
- 제공 결과: 클릭베이트 의심 신호, 판단 이유, 대응 본문과 조건.
- 범위: 기사 이해 지원. 외부 사실 검증, 투자 추천, 기사 차단·순위 변경은 제외.
- 현재 상태: 본선 계획과 모델·검사·사람 승인·제공/보류 CLI 구현. 합성 자동 검사·로컬 GPU의 실제 A.X 합성 기사 추론 확인. 긴 합성 사례의 판단 불가로 전체 모델 스모크 미통과. 허용 개발 입력 미인계·팀원 교차 재현·모델/사용자/운영 시험16개 미실행. 외부 자동 운영 미승인. [실행 안내](docs/model/README.md) · [실제 실행 결과와 한계](docs/model/local-smoke-results.md) · [계약](docs/model/contracts.md) · [완료 기준별 현재 상태](docs/model/limitations.md).

## 팀원 읽는 순서

1. [본선 팀 공유 안내](docs/final_round/README.md). 실행 계획·착수 점검표·공지와 역할별 참고 자료 확인.
2. [최신 기획서](docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.md) · [Word](docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.docx)
3. [클릭베이트 정의와 판정 기준 v2.0](docs/preliminary_v0.1/CLICKBAIT_DEFINITION_AND_CRITERIA.md)
4. [예선 준비 패키지](docs/preliminary_v0.1/README.md)
5. [영향 → 위험 → 통제 → 시험 → 증빙 연결표](docs/preliminary_v0.1/02_TRACEABILITY.md)
6. [파이프라인](docs/preliminary_v0.1/11_PIPELINE.md) · [본선 검증 계획](docs/preliminary_v0.1/10_VALIDATION_PLAN.md)

## 작업 기준

- 11/06 최신 이슈 기준: #14의 필수 자동 문맥 검사·사람 참조 비교는 미구현/미실행. 현재 모델 CLI는 규칙 검사와 사람 검토 기반의 부분 구현이며 Draft PR 검토 대상이다.

- 정책 변경: 기획·정의 검토 → [중앙 등록부](docs/preliminary_v0.1/02_registry.json) 갱신 → 관련 문서·흐름도 갱신 → 정합성 및 시각 확인.
- 등록부 v0.4는 기존 링크 유지를 위해 `preliminary_v0.1` 폴더에서 관리.
- 본선 자원·일정: 주당 고정 시간 배정 없이 착수 점검·실제 작업 소요·의존성에 따라 조정. 예선 문서의 과거 시간 가정은 후속 갱신 대상.
- 초안과 증빙 계획을 실제 시험 결과·제출 승인으로 표시하지 않음.
- [도구 설치·실행](tools/README.md) · [저장소 관리](docs/REPOSITORY_GUIDE.md) · [로컬 원본 준비](docs/LOCAL_SOURCES.md)
- [과거 자료](docs/archive/README.md)는 변경 이력 확인용. 최신 서비스 범위의 근거로 사용하지 않음.

## 저장소 범위

- 포함: 최신 MD·Word, 흐름도, 집계 통계, 문서 검사 기록, 재현 도구, 최소 과거 산출물.
- 제외: 원천 데이터, 대회 제공 원본, 기사 발췌를 포함한 분석 원본, 임시 렌더, 개인 환경 설정.
- [데이터 준비](data/README.md) 후 필요한 분석을 수행. clone만으로 원천 데이터가 확보되지는 않음.
- [LICENSE](LICENSE)는 프로젝트 자체 작성물에 적용. 제3자 자료·데이터·글꼴에는 각 제공자의 이용 조건 적용.
