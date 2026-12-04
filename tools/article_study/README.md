# 대회 서버에서 전체 기사 판정과 주장별 인용 비교

## ④ 인용에서 행동 주체를 다시 확인하는 실험

같은 A.X 최초 응답을 두 경로에 넣는다. 첫 경로는 고정 ⑤ r13을 실행한다. 둘째 경로는 지지 인용이 제목과 같은 행동·대상을 다른 주체에 귀속시키는지 검사한다. 보류할 근거가 없으면 첫 경로에서 얻은 동일한 ⑤ 결과를 사용한다. 두 경로 모두 인용의 문장 번호와 역할을 보존한다.

1. 승인된 내부 투자 기사만 원문 그룹 단위로 구성한다. 기사별 문장 번호, 주장, 역할, 충분한 근거 묶음의 대안, 권리, 노출 이력과 채택 기준을 추론 전에 고정한다. 모형에는 `articles.jsonl`만 읽힌다. `cases.json`과 원응답은 제한 보관한다.
2. #107의 비교 실행기와 가중치 명세를 고정하고, 대회 A100에서 같은 ④ 최초 응답을 한 번만 생성한다. `SELECTOR_STUDY`는 해당 커밋의 `tools/article_study` 디렉터리다. 기사 파일과 참조 해시는 미리 등록한 값과 대조한다. 최초 실행이 끝나면 원응답·실행환경 지문을 더해 `lock.json`을 만든다.
3. 같은 A100에서 아래 명령으로 고정 ⑤와 후속 주체 확인을 대조한다. `lock.json`에는 `articles_sha256`, `cases_sha256`, `ax_raw_sha256`, `ax_environment_sha256`이 필요하다. 대안 인용을 원문만 보고 다시 채점했으면 `--rereads`로 해당 JSONL을 지정한다. 출력할 때마다 새 디렉터리를 쓴다.

```bash
PYTHONPATH=src python "$SELECTOR_STUDY/three_model_diagnosis.py" \
  ax "$AX_WEIGHTS" "$RUN/articles.jsonl" "$RUN/ax"

PYTHONPATH=src:. python -m tools.article_study.action_actor_trial \
  --articles "$RUN/articles.jsonl" --cases "$RUN/cases.json" \
  --ax-run "$RUN/ax" --selector-study "$SELECTOR_STUDY" \
  --citation-models "$CITATION_MODELS" --lock "$RUN/lock.json" --out "$RUN/scored"
```

`private.jsonl`에는 원응답과 인용별 근거 구간이 포함된다. 공개할 수 있는 결과는 `aggregate.json`의 집계와 해시다. 전체 프리뷰 보류, ④가 고른 문장 수, 대상 기사가 실제로 공개될 수 있는 권한은 각각 별도로 확인한다. [사전 고정 및 권리 범위](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/110#issuecomment-7409935582) · [비교 실행기 고정본](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/blob/fb0160c5be59648896958df63088db03740efb03/tools/article_study/three_model_diagnosis.py)

## 전체 기사 비교 실행

- 모델 실행은 A100 CUDA에서 수행. 원문·라벨·체크포인트는 로컬 전용 경로 사용.
- 원천 자료 보유 환경에서 `draw.py --data-root <데이터 경로> --prior-exposure <이전 원문 JSONL> --out <새 실험 폴더>`로 원문 그룹 분리. 실험 폴더의 `gold.jsonl`은 보정·사후 채점 전용.
- `score.py`는 지정한 리비전의 보조 모델에 동일 입력을 순서 반전 전후로 실행. `baseline.py`는 같은 입력의 A.X와 기존 문장 단위 점수 계산. 출력 파일 이름은 `<모델 키>.<분할>.jsonl`과 `base.<분할>.jsonl`. `compare.py select`는 이 파일들이 있는 폴더에서 실행.
- 모델·프롬프트·선택지 순서·보정계수 고정 후 최종 확인 자료 실행. 보정과 선택에 사용한 기사의 성능을 최종 확인으로 집계하지 않음.
- `prepare_probes.py`로 합성 투자 기사와 고정 인용을 생성. `citation_checks.py`로 ⑤만 비교. `claim_trials.py`로 ④ 후보를 바꾸어 같은 ⑤로 검사. `score_links.py`로 단계별 통과와 C5 원문 문장 번호 일치 집계. C5 기록은 주장별 지지·반박 정답과 구분.
- `human_budget.py`는 기존 C5 검토시간을 이용한 동일 대기열 예산 재생. `reader_replay.py`는 실제 추론 출력을 사용해 합성 감독 계정으로 승인·보류·철회·수정·재승인을 재현. 각 도구의 입력 경로는 `--help`로 확인.

- 보조 모델 체크포인트를 비교할 때는 `tools/prepare_models.py --out <연구 폴더> --article-model <키>` 사용. `score.py`는 해당 폴더의 `article`을 지정. 배포 기본 실행에서는 기록에 명시한 최종 가중치와 해시 검사.
- 역할 질문 비교는 `edge_votes.py` 및 `--generic-question` 사용. 별도 KorNLI 대조는 `transfer_split.py --source xnli.dev.ko.tsv --previous-source xnli.test.ko.tsv --out <새 폴더>`로 재구성. 원전은 KakaoBrain KorNLUDatasets의 `0df0fe7d496eb61b092e022e238c2230b29f1cbc` 리비전. 범용 의미 검사 학습 자료 노출 가능성은 별도 한계.
- 생성 오류 보완 후보는 같은 입력에 `claim_trials.py --repair-only`와 `--focused-only`를 각각 실행. `score_links.py --expected-links <합성 참조 JSON>`으로 오류 역할이 통과했는지 비교. `release_check.py`는 최종 CLI가 동일 기사 버전과 A.X 주점수를 유지했는지, 원문 범위와 연결된 문장이 실제로 재현되는지 검사. `compare.py confirm mid --order balanced`로 고정 구성의 기술 대조와 짝지은 오차 차이 재산출.
- `paired_citations.py`로 동일 원문·다른 구성의 과거 및 후속 전체 실행을 기사별로 대조. `fixed_c5.py`는 기존 검토자가 남긴 번호 전체를 한 묶음으로 주고 가능한 역할을 확인하는 별도 진단. 역할의 정답을 역추정하지 않음.
- 제한된 문장 지목 실험은 `pointer_trial.py`에서 기호, JSON 정수 슬롯, 직접 생성한 정수와 원문 구절을 서로 비교. 후보 생성과 모든 원문 의미·승인 조건을 독립적으로 재검사. 실제 C5 판단이나 기존 승인으로 새 기사 버전을 대신 승인할 수 없음.

- 후속 확인에는 `draw.py --follow-up`과 앞선 모든 원문 그룹을 포함한 `--prior-exposure` 사용. 보정계수·모델 선택은 기존 64건에서 고정. 첫 확인의 기사나 라벨을 후속 자료로 재사용하지 않음.
- `prepare_probes.py`의 `event-controls.jsonl`은 대상·시점·부정절 등 지지·반박 반례의 판정용 입력. `event-ref.json`은 채점 전용. 실제 의미 모델 검사는 `citation_checks.py`로 실행. 같은 예제에서 세 모델이 지목된 의미 역할에 0.98의 확률을 주도록 고정하는 별도 회귀는 `tests/test_investment_citations.py`에 수록.

## 주장별 인용과 반박 규칙의 분리 시험

- 기존 전체 기사 추론 명령에 `--audit-claim-links`를 추가하면 같은 A.X 응답의 최초 지목을 `claim_audit.jsonl`에 별도 기록. 기사 버전·제목 위치·문장 번호·원문 위치·역할·미확인 사유 보존. 동일 번호의 원문은 한 번만 수록. 해당 파일은 허용된 내부 환경에서 원문 선판정을 마친 검토자에게만 제공.
- 8문장 이상인 본문에서 한 주장의 지지로 전 문장을 지목하면 `full_body_support`로 기록하고 그 주장만 검사 보류. 번호와 역할을 먼저 검증하고 32개를 넘는 전량 지목도 절단 없이 구분. `review_status: partial`은 일부 근거 연결만 확인된 상태. `held`와 각 연결의 `attribution_detail`로 지목 미실행·실패, 직접 인용 미검출, 인용 내용·발언 주체 미확인을 구분.
- `context_cues`는 본문에서 찾은 미지목 조건·예외·부인의 검토 단서. 문장 번호로 `context_sentences`에서 원문과 위치를 확인. 주장과 겹치는 표현 또는 바로 앞 지목 문장과 연결되는 표현으로 찾으므로 빈 목록에서도 추가 조건이 남아 있을 수 있음. 이 단서는 내부 연결 검사의 점수·판정이나 독자 표시 승인에 사용하지 않음.
- `--audit-claim-links --audit-missing-conditions`를 함께 사용하면 최초 지지 지목을 기준으로 A.X가 전문에서 빠진 조건을 한 차례 추가 검색. 주장당 최대 두 문장. `condition_review`에 새 문장·기존 근거 번호·연결 단서·원문 위치를 기록. 사람 검토가 필요한 후보는 `held`로 표시하며 명시적으로 다른 주체나 시점은 후보 원문에서 제외. 기존 인용의 ⑤ 검사와 독자용 출력은 별도 경로. `no_linked_candidate`는 이 검색에서 찾은 연결이 없는 상태.
- `date_role_audit.py`는 비공개 입력의 `article`, 최초 지지 문장 번호 목록 `first`, 검토 문장 번호 `target`에서 날짜 역할과 원문 위치를 기록. 결과에는 세 입력 필드를 정규화한 `input_hash`, 기사 지문, 최초 지목 번호, 검토 번호를 보존한다. `plain_dates`는 날짜 표현 수를 확인하는 데 쓰고, `roles`는 시작일과 종료일이 명시된 기간을 한 항목으로 표시. `period_start_span`과 `period_end_span`으로 각 끝점 확인. 이미 지목한 문장은 후보에서 빼고, 제목과 연결이 미확인인 기간은 결과에서 열람할 수 있다.
- 질문형 제목은 원문 답 후보에서 주당·총액·비율 등의 표기를 확인. 진위 판정에서 보류. 같은 기사에서 다른 주장의 검증 결과는 별도로 열람 가능.
- `claim_ablation.py`로 기사 단위와 주장별 지목, 기존 반박 검사와 긍정 반례 검사의 네 조합을 같은 원문에 적용. 출력의 `complete`는 각 시험 경로가 내부 기준을 충족했는지 나타냄. 독자 제공 여부는 기존 승인 경로에서 결정.
- 각 실행 행에 정규화한 입력 전체의 SHA-256을 기록. 채점 전에 기사 버전과 지목 문장 번호·역할까지 대조. 입력 해시가 없거나 한 항목이라도 바뀌면 재실행 필요.
- 입력 한 행에는 `id`와 버전·권한이 포함된 `article` 필요. 앞선 A.X 입력을 재생할 때는 원래 결과의 `article_hash`를 `source_article_hash`로 전달하고 `nominations`에 최초 `reason`·주장 순서별 `links`를 전달. 새 추론은 `--ax-dir` 사용. 원문·정답·시험 결과는 분리 보관.
- 사람 지정 인용을 시험할 때는 `fixed`에 원래 제목·사유와 지지·반박 문장 번호를 전달. 사람이 주장별 연계까지 남긴 경우에만 해당 `nominations`도 제공. 범위·역할이 없는 기록을 독립 정답으로 사용하지 않음.
- 사후 기사 단위 채점 참조는 최종 인용과 역할 배치까지 고정한 `target` 지문별 참·거짓 매핑이다. 기사 ID만 있는 참조를 재선택된 인용에 적용할 수 없다. 참조가 없는 조합은 미채점 건수로 남긴다. 주장별 3분류와 재선택을 끈 대조는 [#57 비교 방법과 회귀 결과](issue57_evaluation.md)에 정리했다.

```bash
python tools/article_study/claim_ablation.py --input inputs.jsonl --out decisions.jsonl --nli-dir models/nli --citation-dir models/citation
python tools/article_study/grade_claim_ablation.py --inputs inputs.jsonl --outputs decisions.jsonl --reference locked_roles.json
```

### #57 날짜·기간 검토 재현

이미 검토한 기사 8건에서 원문 버전과 저장한 최초 인용을 맞춰, 최초 인용 밖 165문장을 다시 검사했다. 최종 코드로 날짜 표현 39개를 읽었고, 한 기간의 두 끝점을 묶은 역할 기록은 38개였다. 시행 예정일과 전액 상환 기한은 각각 검토 후보로 남았다. 연체 발생 대상 기간은 시작과 끝을 함께 표시했으며 제목과의 연결은 미확인으로 남겼다. 날짜 표기 처리를 보완하기 전에는 날짜 표현 37개를 읽었고 검토 후보는 같은 두 건이었다.

이 결과는 검토자가 볼 원문 위치와 조건을 찾는 회귀 확인이다. 시행일과 자격 기준일의 월·연도가 다르면, 같은 조치여도 현 사안 연결 규칙이 연결을 보류하거나 날짜가 충돌한다고 표시할 수 있다. 서로 다른 날짜가 붙은 복합 문장은 원문에서 각 역할을 확인해야 한다. 도구가 표시한 후보 수로 기사 인용 정확도나 검토 시간의 개선을 추정할 수 없다. 자동 채택을 검토할 때는 독립적으로 판정한 미사용 기사에서 조건을 놓친 건수와 다른 사안의 날짜를 잘못 연결한 건수를 함께 확인한다.

```bash
PYTHONPATH=src python tools/article_study/date_role_audit.py --input private-inputs.jsonl --out private-date-audit.jsonl
python -m pytest -q tests/test_date_role_audit.py tests/test_claim_audit.py
```

현재 전체 기사 기본 실행은 구조 고정 B와 r13이다. 당시 Phase 1 기본 조합은 `--citation-version r9`로 재현한다. 수량 표현을 구분하는 r10을 실험하려면 `clue live`, `infer`, `designate`에 `--citation-version r10`을 지정한다. r10 실행은 별도 지문을 기록한다. r9 보정 설정으로 r10 결과를 읽으면 보정값이 비고 검토 경로로 간다.
