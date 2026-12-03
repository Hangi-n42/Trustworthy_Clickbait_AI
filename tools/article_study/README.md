# 대회 서버에서 전체 기사 판정과 주장별 인용 비교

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
- 질문형 제목은 원문 답 후보에서 주당·총액·비율 등의 표기를 확인. 진위 판정에서 보류. 같은 기사에서 다른 주장의 검증 결과는 별도로 열람 가능.
- `claim_ablation.py`로 기사 단위와 주장별 지목, 기존 반박 검사와 긍정 반례 검사의 네 조합을 같은 원문에 적용. 출력의 `complete`는 각 시험 경로가 내부 기준을 충족했는지 나타냄. 독자 제공 여부는 기존 승인 경로에서 결정.
- 각 실행 행에 정규화한 입력 전체의 SHA-256을 기록. 채점 전에 기사 버전과 지목 문장 번호·역할까지 대조. 입력 해시가 없거나 한 항목이라도 바뀌면 재실행 필요.
- 입력 한 행에는 `id`와 버전·권한이 포함된 `article` 필요. 앞선 A.X 입력을 재생할 때는 원래 결과의 `article_hash`를 `source_article_hash`로 전달하고 `nominations`에 최초 `reason`·주장 순서별 `links`를 전달. 새 추론은 `--ax-dir` 사용. 원문·정답·시험 결과는 분리 보관.
- 사람 지정 인용을 시험할 때는 `fixed`에 원래 제목·사유와 지지·반박 문장 번호를 전달. 사람이 주장별 연계까지 남긴 경우에만 해당 `nominations`도 제공. 범위·역할이 없는 기록을 독립 정답으로 사용하지 않음.
- 사후 채점 참조는 입력 ID별 참·거짓 매핑. 참은 지정된 역할의 근거로 적절하다는 판정. 같은 기사에서도 다른 역할은 별도 ID로 기록. 참조가 없는 시험에서는 신규 통과·추가 보류의 옳고 그름을 미측정 처리.

```bash
python tools/article_study/claim_ablation.py --input inputs.jsonl --out decisions.jsonl --nli-dir models/nli --citation-dir models/citation
python tools/article_study/grade_claim_ablation.py --inputs inputs.jsonl --outputs decisions.jsonl --reference locked_roles.json
```
