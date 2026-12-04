# 투자 기사 294개 정책 비교의 재현 절차

[사전 고정한 탐색 범위](../../docs/final_round/evidence/pareto_294/protocol.json) · [294개 설정과 지문](../../docs/final_round/evidence/pareto_294/policies.json) · [선행 연구 원문 노출 범위](../../docs/final_round/evidence/pareto_294/inputs_and_exposure.json)

## 입력과 실행 환경

- 보정과 선택은 #35의 원문 그룹 분할 사용. `inputs.py`는 허용된 비봉인 인계본과 원천 라벨로 동일 버전의 입력과 참조를 복원한다. 두 분할 모두 300건이다.
- GPU 입력은 기사 ID, 버전, 제목, 본문, 로컬 추론과 인용 권한만 포함한다. 원천 가공 여부와 사람 판단, 이전 조치, 검토시간 파일은 분석 환경에만 둔다.
- 대회 A100 한 장에 서비스 기본 모델 전체를 로드한다. 실행기에서 파일, 프롬프트, 추론 정밀도, 검사 버전과 환경 지문을 기록한다. 선택과 봉인은 보정과 일치하는 모델 지문을 요구한다.
- 아래의 `RUN_SHA`는 실제 GPU 실행 커밋이다. `RUN`은 접근 제한 실행 디렉터리, `PUBLIC`은 사전 고정한 공개 파일 디렉터리다. 각 단계는 새 출력 디렉터리를 사용한다. Python 환경과 커밋은 공개 실행 영수증에서 확인한다.

## 보정과 선택

```bash
export PYTHONPATH=src:.
models=(--code-sha "$RUN_SHA" --ax-dir "$AX_DIR" --nli-dir "$NLI_DIR" --citation-nli-dir "$CIT_DIR" --article-judge-dir "$SERVICE_QWEN4")
python -m tools.pareto_study.infer --stage calibration "${models[@]}" --input "$CAL" --input-sha256 "$CAL_SHA" --out "$RUN/cal"
python -m tools.pareto_study.observations calibration --articles "$CAL" --run "$RUN/cal" --protocol "$PUBLIC/protocol.json" --reference "$CAL_REF" --out "$RUN/fit"
python -m tools.pareto_study.infer --stage selection "${models[@]}" --input "$SEL" --input-sha256 "$SEL_SHA" --crt "$RUN/fit/crt.json" --crt-sha256 "$CRT_SHA" --policies "$PUBLIC/policies.json" --policies-sha256 "$GRID_SHA" --out "$RUN/sel"
python -m tools.pareto_study.observations selection --articles "$SEL" --run "$RUN/sel" --protocol "$PUBLIC/protocol.json" --crt "$RUN/fit/crt.json" --groups "$SEL_GROUPS" --out "$RUN/sel_obs"
python -m tools.pareto_study.analyze selection --rows "$RUN/sel_obs/observations.jsonl" --references "$SEL_HUMAN30" --out "$RUN/selected"
```

- 보정 함수의 원래 반복 실패 판정을 유지한다. 서로 다른 두 원문 그룹에서 같은 근거 실패가 기록되면 현행 함수가 양쪽 자동 경로를 제한한다. 보정 지문 불일치, 실행환경 장애, 실제 인용 보류 횟수는 각각 확인한다.
- 모든 설정이 같은 ② 출력을 사용한다. 선택에서는 어느 설정 하나라도 설명 준비를 요청한 기사만 ④·⑤를 한 번 실행한다. 산출한 세 단계는 최초 경로, 기술 검사 상태, 인용 권한을 반영한 후속 경로다. 미표시는 AI 설명에 대한 결정이다.
- 선택·봉인 관측 레코드는 추론에 사용한 서버의 동일한 Python 환경에서 GPU를 끄고 생성한다. macOS에서 선택 점수를 재계산했을 때 300건 중 1건에 1 ULP 차이가 있었다. 원래 서버에서 원응답을 재생해 신호가 정확히 일치하는지 검사했다.
- 독립 사람 참조는 기사 버전·그룹이 일치한 30건이다. 새 출력에 결속된 사람 조치가 있어야 공식 `choose`를 실행한다. 그 조건이 없을 때는 초기 경로 위험과 후속 검토 요청으로 그림자 전선을 산출한다. `workload.py`는 명시적 과거 시간 추정치만 사용해 동일 30건의 예산 민감도를 계산한다.
- 294개 전체와 전건 검토 기준선을 대조한다. 기사별 세 단계가 모두 같은 설정은 한 경로 패턴으로 묶는다. 우선순위의 안정성은 독립 참조 원문 그룹을 300회 재표집한 결과와 하나씩 제외한 결과로 확인한다.

## 동결과 단회 경로 검증

```bash
python -m tools.pareto_study.freeze_routes --protocol "$PUBLIC/protocol.json" --selection "$RUN/selected/public.json" --selection-run "$RUN/sel/run.json" --crt "$RUN/fit/crt.json" --calibration "$RUN/fit/calibration_summary.json" --exposure "$PRELOCK_EXPOSURE" --reference "$SEL_HUMAN30" --observations "$RUN/sel_obs/observations.jsonl" --eval-commit "$EVAL_SHA" --out "$RUN/locked"
```

- 동결 산출물은 `selected.json`과 `second.json`이다. 동결 파일과 두 파일의 바이트 SHA-256을 봉인 개봉 전에 기록한다. 검증할 정책이 없으면 별도 기준선인 `HUMAN_ALL` 한 개만 등록한다.
- 원래 봉인의 `infer --stage sealed` 실행은 공통 원장에 입력 SHA-256으로 최초 실행을 등록한다. 후속 확인에는 보존한 실행 원응답과 분석 명령을 사용한다. 같은 봉인을 재실행하거나 공식 사람 조치를 새로 채우는 작업은 이 검증의 범위 밖이다.
- 최초 실행 시 선택과 동일한 모듈에 `--stage sealed`, 동결한 기사와 그 SHA, `--crt --crt-sha256 --policies --policies-sha256 --freeze --freeze-sha256 --sealed-ledger`를 전달한다. 이때 정책 입력은 `selected.json`이다. 공통 원장의 claim/complete, 원응답, 시작·종료, 모델·환경 지문을 보존한다.
- 경로의 사후 집계는 `observations sealed`로 만든 관측 파일과 아래의 영수증 대조 순서다. 집계 명령은 저장된 관측을 읽고, 단회 실행과 동일한 봉인 입력·원응답·정책·코드·모델 지문인지 확인한다. 봉인에 사람 정답이 없어 사람 기준 오탐·미탐과 실제 독자 표시는 미측정이다.

```bash
python -m tools.pareto_study.analyze sealed \
  --rows "$seal_obs/observations.jsonl" --observation-receipt "$seal_obs/observation_receipt.json" \
  --run-receipt "$seal_run/run.json" --completion "$completion_receipt" \
  --second-freeze "$locked/second.json" --frozen-policies "$locked/selected.json" \
  --selection-public "$selection_report" --out "$new_output"
```

당시 보정·추론 소스는 `dbe6d4e06f2c146b213fbcf623e51ce8146f2f9e`에 고정돼 있다. 기사별 처리로 운영 설정을 변경한 뒤에도 #112의 보정·단회 실행 영수증과 공식 집계는 이 버전의 기록으로 보존한다. [운영 방침 변경](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/114)
- 새 봉인 원문과 선행 실험 원문은 정책 동결 이후에만 `exposure check-after-lock`으로 대조한다. 원문 일치 또는 5단어 유사 중복이 발견돼도 대체 기사 추첨과 모델 재실행은 하지 않는다.
- 발표용 그림과 결정표는 `python -m tools.pareto_study.figures --selection ... --sealed ... --grid ... --out ...`으로 공개 집계에서 렌더링한다. 원문, 기사별 후보와 사람 판단, 역할 키는 공개 자료에서 제외한다.

## 사후 최초 경로 진단

공식 집계와 새 봉인 검증을 마친 뒤 선택 자료에서만 반복 실패 표시 하나를 분리한 결과를 보려면 아래 명령을 사용한다. 선택 관측 및 사람 참조의 바이트 해시를 동결 기록과 대조한다. 산출값의 검토 건수는 최초 경로에 한정한다.

```bash
python -m tools.pareto_study.first_route_sensitivity --lock "$RUN/locked/second.json" --observations "$RUN/sel_obs/observations.jsonl" --references "$SEL_HUMAN30" --out "$RUN/selection_only_sensitivity.json"
```

## 기사별 규칙의 최종 경로

#116은 선택 300건에서 ④·⑤ 이후 검토 재유입을 포함한다. 서비스 기준 커밋은 `c0a2179ee6bc44ee9ca9037e7e68470332cb48b5`, 추가 3건의 A100 실행 커밋은 `ecb57045760cb1c8d738c4764c218f858644dddc`다. 원자료 보유자는 #112 선택 디렉터리를 `STUDY`, #114의 15건 원응답 및 원장 디렉터리를 `REUSE`, 새 비공개 출력 디렉터리를 `WORK`로 지정한다. 아래 첫 명령은 원자료 해시를 확인하고 차집합 입력과 계획을 작성한다.

```bash
export PYTHONPATH=src:.
python -m tools.pareto_study.final_routes prepare --study "$STUDY" --reuse "$REUSE" --out "$WORK/prepared"
```

대회 A100에는 실행 소스, `plan.json`, 정답 없는 `delta.jsonl`만 전달한다. 계획 SHA-256은 `dd1cb039fa9edf9c4557c4eaf059b605bf1b7153c15b8143e048aa9e3c4ea837`이다. ② 점수는 검증한 기록을 읽고, ④·⑤는 기존 서비스 진입점에서 실행한다. 원응답과 영수증을 회수한 뒤 집계한다.

```bash
python -m tools.pareto_study.final_routes run --plan "$WORK/prepared/plan.json" --plan-sha256 "$PLAN_SHA256" \
  --batch "$WORK/prepared/delta.jsonl" --out "$WORK/gpu" --ax-dir "$AX_DIR" --nli-dir "$NLI_DIR" \
  --citation-nli-dir "$CIT_DIR" --article-judge-dir "$SERVICE_QWEN4"

python -m tools.pareto_study.final_routes summarize --study "$STUDY" --reuse "$REUSE" \
  --plan "$WORK/prepared/plan.json" --run "$WORK/gpu" --out "$WORK/comparison"
python -m tools.pareto_study.final_route_figure "$WORK/comparison/public.json" "$WORK/final_frontier.png" --font "$KOREAN_TTF"
```

공개 집계에 포함된 추가 실행 영수증과 재사용 영수증 해시로 검증한다. 시간 필드가 있는 원응답은 재실행 시 새 해시가 생기므로 관측 경로·근거 실패·위험 건수 재현과 보존된 파일의 바이트 무결성을 각각 확인한다. [결정표와 그림](../../docs/final_round/evidence/FINAL_ROUTING_PARETO.md)

184건 잠정 한도 확정 후의 결정표는 위 선택 집계에 건수 제한을 먼저 적용한다. 다음 명령은 한도 이내·초과 정책 ID 및 재계산한 4개 지표 전선을 `capacity.json`에, 겹친 정책 수를 표시한 그래프를 `capacity_frontier.png`에 저장한다.

```bash
pub=docs/final_round/evidence/pareto_article_scope
python -m tools.pareto_study.capacity_frontier "$pub/selection.json" "$pub" --font "$KOREAN_TTF"
```
