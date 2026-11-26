# v3.3 개발 실행 결과와 재현 방법

**국내 투자 관련 기사 36건을 실제 로컬 모델에서 처리한 결과, 근거 검사를 통과한 후보는 3건이었다. 독자용 설명은 0건이었다.** 36건 모두 하나 이상의 필수 판단에서 답을 확정하지 못해 전건 검토 대기였다. 원문 인용 공개 권한 역시 전체 36건에서 열어 두지 않았다. 독자 표시 기능은 이용을 허용한 별도 합성 기사에서 확인했다.

## 어떤 자료로 어디까지 확인했는가

| 확인할 내용 | 실행 결과 | 해석 |
|---|---|---|
| 원천 자료와 분할 | AI-Hub Training의 경제·IT과학·세계 × P1/P2 × 변경/정상 12개 층에서 각 3개 원문 그룹. 보정·선택·개발 확인용 각 12건. 이전 평가 40건 및 이번 선정본 사이에서 원문·변형 본문 정규화 해시와 5단어 유사 중복 점검 | 팀 데이터조사의 Tier 1·2 취지에 따라 투자 단서가 있는 240~3,200자 기사를 표적 선정. 기사 모집단의 오류율을 추정하는 표본으로 사용 불가 |
| 제목 변형 DQ-1 | A.X 점수 산출 12/36, 판단 불가 선택지 우세 24/36 | 24건에는 점확률을 부여하지 않음. 형식 확률합 부족과 판단 불가를 원장에서 분리 |
| 본문 이탈·파급력 | DQ-1b 점수 산출 5/36. I=1은 2건, I=3은 6건, 파급력 불명 28건 | I는 모델 예측. 사람의 독립 기준 등급은 미확보 |
| 근거 생성·검사 | 독립 의미 관계 미확인 26건, 잘못된 문장번호 목록 7건, 통과 3건 | 통과는 규칙·모델 간 일치. 사람의 의미 정확도 판정은 미측정 |
| Platt 보정 | P1 보정 대상 6건 중 A.X 3건, J-ALT 6건에 유효 점수. 개발 확인 P1 유효 분모는 각각 2건·6건. J-ALT의 Brier 오차가 0.152에서 0.648로 증가 | 개발 표본에서 보정 후 악화. 보정기·기준·자동 범위 승인 보류 |
| 동일 본문 제목 대조 | 원천의 P1 변경 9쌍 중 양쪽에 점수가 있는 1쌍에서 변경 제목의 점수 상승. 8쌍 판단 불가 | 독립 사람이 사전 확정한 20쌍 시험은 미실행 |
| 한국어 인용 대조 | 고정 합성 6개에서 지지·반박·무관 각 2개 모두 사전 기대와 일치. 무관 문장 오통과 0/2, 유효 지지·반박 오보류 0/4 | 자동 생성물이나 실제 한국어 금융 뉴스의 일반 성능 근거로 사용 불가 |
| 시간과 실행 환경 | Apple M4 Max, A.X FP16 MPS, 독립 NLI CPU. 36건 추론·근거 생성 및 검사 합계 약 296초, 건당 중앙값 8.07초. 모델 로드·파일 검증 제외 | 기타 하드웨어 지연, 최대 메모리, 운영 처리량 미측정 |
| 실제 모델과 감독 연결 | 별도 합성 기사에서 실제 A.X 후보와 NLI 결과를 사용. 승인 전 표시 없음 → 스크립트가 시험 역할로 원문 판정 잠금·AI 열람·승인 → 인용 포함 프리뷰 → 철회 안내 확인 | 사람이 실제로 판정한 h 또는 C5 기록은 0건. 단계 2 외부 승인 없음 |
| 이중 정책과 사고 복구 | 동일한 합성 4건과 검토 예산 1분에서 오탐 우선은 FP 0·고파급 FN 1, 고파급 미탐 우선은 FP 1·고파급 FN 0. 정상·사고 주입 시나리오에서 미표시도 소급 조회하고 기술 계정 재개 거부 확인 | 값과 예산은 시험 입력. 실제 사람 성능 비교와 독립 봉인 모두 미실행 |

[독립 평가에서 제외할 개발 그룹 지문](./development_groups.json) · [J-AX·J-ALT 수치와 실패·분모](./engineering_results.json) · [모델에서 독자 표시까지의 결과](./roundtrip.json) · [동일 예산 정책 대조·시간순 시나리오](./policy_control.json)

![유효 점수가 있는 개발 확인 기사에서 본 원시 점수와 보정 점수](./calibration.png)

## 팀원이 바로 재현할 작업

Python 3.11 이상에서 저장소 루트 기준으로 실행. CPU만 있는 환경에서도 첫 세 명령으로 제어 경로를 검증할 수 있다.

~~~sh
python -m pip install -e ".[test]"
python -m pytest -q
python -m clue demo --out .clue-private/my-demo
python tools/policy_control.py --out .clue-private/my-policy-control.json
~~~

- `my-demo/demo.json`에서 기사별 최초 판정 잠금, 승인, 실제 표시, 철회와 무권한 재개 거부의 순서를 확인. SQLite·역할 키는 같은 전용 디렉터리에 보존. 다시 실행할 때 새 출력 경로 사용.
- 개발 자료 사용 전 원본 이용 조건과 로컬 접근 권한 확인. 추론 담당자에게는 기사 입력만 전달. 보정·선택·봉인 참조를 분리하고 이번 36개 그룹은 개발 열람 이력으로 전달.
- 실제 모델은 오프라인 스냅샷 사용. A.X는 `skt/A.X-4.0-Light`의 `ba21c20` 버전, J-ALT는 `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli`의 `0a71e92` 버전. 저장소 라이선스는 각각 Apache 2.0과 MIT. 한국어 투자 뉴스의 품질은 위 개발 실험 범위에 한정. [A.X 모델 카드](https://huggingface.co/skt/A.X-4.0-Light/tree/ba21c20ea1b31ded1ec3e2fb432335077dc4be98) · [독립 NLI 모델 카드](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/tree/0a71e92a985b6e1ad1828cf67ce9c459639c1dca)
- `AX_DIR`에는 모델과 배포 파일의 체크섬이 필요. 다운로드·준비 명령은 [도구 안내](../../../tools/README.md) 참조. 각 명령에 새 출력 디렉터리 지정.

~~~sh
python -m pip install -e ".[inference]"
python tools/select_investment_dev.py --training-labels "$TRAINING_LABELS" --exclude-eval-zip "$OLD40_ZIP" --out .clue-private/sample
python -m clue infer --input .clue-private/sample/articles.jsonl --out .clue-private/model --ax-dir "$AX_DIR" --nli-dir "$NLI_DIR" --device mps --pairs .clue-private/sample/references.jsonl
python -m clue calibrate --scores .clue-private/model/scores.jsonl --reference .clue-private/sample/references.jsonl --out .clue-private/development-crt.json
python -m clue init --out .clue-private/local
python -m clue configure --db .clue-private/local/ledger.sqlite --key .clue-private/local/lead.key --crt .clue-private/development-crt.json --phase 1
python -m clue ingest --db .clue-private/local/ledger.sqlite --key .clue-private/local/tech.key --input .clue-private/sample/articles.jsonl --scores .clue-private/model/scores.jsonl
python -m clue list --db .clue-private/local/ledger.sqlite
python -m clue show --db .clue-private/local/ledger.sqlite --case DEV33-001
~~~

## 구현 경계와 다음 독립 검증

- 기사 수정 수신 즉시 이전 프리뷰 무효화. 추론 도중 중지되면 뒤늦은 결과의 공개 거부.
- C2에서 제목 전체를 원문 그대로 유지. 명시적 구분자로 나뉜 복합 제목은 구절별 의미도 검사. 검증되지 않은 회사 별칭이나 숫자 표기는 자동 보류될 수 있음. NLI는 원문과 제목의 관계를 추정하며 외부 사실을 검증하지 않음.
- 기사마다 모델 요청·원시 토큰 확률·생성 원문·실패 사유·구간별 소요시간을 로컬 JSONL에 보존. Git에는 원문을 복원할 수 없는 집계·기술 결과만 게시.
- `clue reader`와 `clue original`이 뉴스 연동면. CLI 데모가 구현 대상. 실제 사업자 URL·계정 인증·외부 뉴스 배포와 운영 효과는 미검증. 역할 키·SQLite 원본 접근은 로컬 운영자 신뢰 경계에 있음.
- 서로 다른 보정 그룹에서 같은 근거 실패가 반복되어 이번 개발 CRT에서는 두 우선순위 모두 자동 경로를 제외. 원인 범위를 식별하고 새 그룹에서 재시험한 후 별도 변경 가능.
- 자동 권한은 기본 미발급. 현재 자료로는 비공개 실제 자동화 범위도 승인 불가. 독립 y·I*, 사람 단독 h, 실제 C5를 동일 원문 그룹과 기한으로 확보한 후 정책 선정 및 봉인 1회 수행. 팀장의 후보 동결과 범위 승인을 별개 사건으로 기록.
- 빠른 루프는 확인된 파급력 범위에 한해 중지 가능. 관련된 과거 자동 미표시를 포함해 조사하며 원인 범위를 한정할 근거가 부족할 때는 전체 범위를 중지. `clue dashboard`에서 사고 ID와 처리 이력 조회. 실제 장기 배포 효과는 미측정.

[설계 흐름도](../PIPELINE.md) · [이슈별 담당과 완료 기준](../TEAM_EXECUTION_PLAN.md)
