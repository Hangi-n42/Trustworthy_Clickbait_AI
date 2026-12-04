# CLUE · 투자 뉴스 제목을 원문 근거로 확인하는 서비스

CLUE는 투자 뉴스 제목이 본문보다 강한 주장을 하는지 살피고, 검증된 경우 독자가 목록에서 이유와 원문 문장을 펼쳐 볼 수 있게 한다. 사람 검토, 권한 확인, 오류 철회까지 같은 기사 ID로 추적하는 TRAITHON 2026 본선 프로젝트다.

| 먼저 볼 자료 | 용도 |
|---|---|
| [본선 설계와 제출 문서](docs/final_round/README.md) | 팀 합의 v3.3, BaseKit 7종, 추적표 |
| [기사 처리 흐름도](docs/final_round/PIPELINE.md) | 입력·근거 검사·사람 감독·철회와 독자 화면 |
| [담당·검증 기준](docs/final_round/TEAM_EXECUTION_PLAN.md) | #34~41 산출물과 승인 권한 |
| [구현 및 실행 결과](docs/final_round/evidence/IMPLEMENTATION.md) | 실행 범위·모델·한계와 재현 근거 |
| [데이터 안내](data/README.md) | 허용 입력과 개발용 자료 |

### 시작하기

프로젝트 루트에서 패키지를 설치한 뒤 쓰기 가능한 새 출력 경로로 실행한다.

```bash
python -m pip install -e .
python -m clue demo --out ./local-demo
```

시연 기록 `local-demo/demo.json`의 기사 A에는 최초 승인, 수정 접수 직후의 철회 안내, 새 근거 검사, 재승인이 같은 ID로 남는다. 기사 B와 C에서는 근거가 없거나 검사가 실패할 때 독자에게 보이는 상태를 확인할 수 있다. [투자 기사 처리와 수정 재현](docs/final_round/evidence/ARTICLE_LIFECYCLE.md)

실제 모델 실행에는 사용이 허용된 입력과 A.X, 전체 기사 보조 판정 모델, 인용 검증 모델의 로컬 가중치가 필요하다. 출력 폴더에는 원문과 검사 결과가 포함될 수 있으므로 로컬에서 관리한다. 합성 시연, 실제 모델 추론, 독립 평가와 운영 승인의 결과를 구분한다.

[예선 원본](docs/preliminary_v0.1/) · [v3.3 이전 코드 아카이브](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/tree/feature/archive-pre-v33)

일반 추론 설치는 `python -m pip install -e ".[inference]"`. `infer`, `live`, `designate`는 ④ 구조 고정 B와 ⑤ r13을 기본으로 사용한다. 최초 Phase 1 결과 재현은 `--citation-version r9`로 실행한다. 기존 보정 파일로 새 결과를 처리하면 사람 검토로 이동한다. [기본 설정과 적용 근거](docs/final_round/PIPELINE.md#현재-실행-기본값)

전체 기사의 왜곡 가능성 판정과 주장별 인용 검증은 [A100 비교 결과와 실행 방법](docs/final_round/evidence/ARTICLE_JUDGE_AND_CLAIMS.md) 참조. 이전 시험 기록은 [v6 투자 기사 인용 검증](docs/final_round/evidence/INVESTMENT_CITATION_CHECK.md)과 [v5.2 실험](docs/final_round/evidence/CITATION_COVERAGE.md)에 보존.
