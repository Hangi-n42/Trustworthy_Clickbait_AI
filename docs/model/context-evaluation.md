# 자동 문맥 검사 검증과 독립 평가

## 정답 없는 40건 실행 · #31

실행 코드 커밋은 `88a3b70d73f86be891442e1bab4a9664a7856265`다. 이 커밋의 SHA를 [실행 설정](issue31-freeze/config.json)에 기록하고, 설정·프롬프트·도구·Windows 환경을 [잠금 파일](issue31-freeze/execution-lock.json)에 고정했다. 두 파일이 들어 있는 커밋을 체크아웃하면 실행기가 작업 폴더의 소스 및 의존성 목록을 위 코드 커밋과 대조한다.

| 고정 항목 | 값 |
|---|---|
| 모델 | `skt/A.X-4.0-Light` · `ba21c20ea1b31ded1ec3e2fb432335077dc4be98` |
| 계산 환경 | Windows · RTX 4060 Ti 8GB · CUDA 12.8 · NF4 4비트 · 이중 양자화 · FP16 계산 · CPU lm_head |
| 생성·검사 | greedy · 출력 최대 1,024토큰 · 생성당 120초 · 추론/검사 프로세스당 600초 · `ax-context-v18` |
| 실행 설정 해시 | `b66c259e42b055faf75c70b10d61336cd4157e059351e67fbe5cee12e04f9282` |
| 잠금 파일 해시 | `4c8730588e583875505cb39c1e519191a4818d0d16d2f2b1bb5f57f3a94401cf` |

두 JSON 해시는 파싱한 값에 `clue.records.digest`를 적용한 값이다. 원문 JSONL은 전달받은 파일 그대로 바이트 SHA-256을 사용한다. 실행 설정의 `code_revision`은 위 커밋을 가리킨다. 이후 설정 파일과 문서를 추가한 커밋 번호는 실행 기록의 `checkout_revision`에 따로 남는다.

팀의 2차 고정 기록과 중립 JSONL을 인계받아 실행한다. 2차 고정 기록은 아래 여덟 필드로 구성한다. 사람 판정 원본은 제한 공간에 보관하고 기록에는 확정 파일의 해시를 적는다. 입력과 결과는 접근 제한 폴더에 둔다.

| 필드 | 값 |
|---|---|
| `freeze_ref` | #31의 2차 고정 승인 기록 링크 |
| `frozen_at` | 실제 고정 시각. 시간대가 있는 ISO 8601 문자열 |
| `human_reference_sha256` | 확정한 사람 참조 파일의 바이트 SHA-256 |
| `checkout_revision` | 설정과 잠금 파일까지 포함해 팀이 승인한 실행 체크아웃 커밋 |
| `code_revision` | `config.json`에 고정한 실행 코드 커밋 |
| `execution_lock_hash` | `clue.records.digest`로 계산한 잠금 파일의 JSON 해시 |
| `input_sha256` | 인계받은 정답 없는 40건 JSONL의 바이트 SHA-256 |
| `development_groups_hash` | 개발 노출 그룹 ID JSON 배열을 파싱한 뒤 적용한 `clue.records.digest` |

승인한 기록 파일의 바이트 SHA-256을 인계자에게 받아 `--freeze-ref-sha256`으로 전달한다. 실행기는 기록의 해시와 실행 커밋, 잠금 해시, 입력 해시, 그룹 해시를 대조한 뒤 입력을 읽는다. `setup.json`에는 승인 링크, 실제 고정 시각, 기록과 사람 참조 파일의 해시를 남긴다. 저장소 루트에서 기존 Windows 서명 환경과 모델 캐시를 사용한다.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$env:HF_HUB_OFFLINE = '1'
python -X utf8 tools/run_blind_evaluation.py --input $inputFile --input-sha256 $handoffSha256 --config docs/model/issue31-freeze/config.json --execution-lock docs/model/issue31-freeze/execution-lock.json --development-groups $developmentGroupsFile --freeze-ref $teamFreezeFile --freeze-ref-sha256 $teamFreezeSha256 --out $newPrivateFolder
```

합성 연습에서는 같은 설정과 잠금 파일에 `--synthetic-smoke`를 붙이고 소수의 합성 입력을 사용한다. 합성 연습에서는 위 명령의 개발 그룹·팀 고정 기록·팀 고정 기록 해시 인자를 생략할 수 있다. 독립 실행은 실행 코드·설정·환경을 대조한 뒤 전체 입력을 검사한다. 각 기사마다 공식 `infer --evaluation`을 호출하고 후보가 있으면 `check --evaluation`을 호출한다.

`ledger.json`에 모든 기사와 후보 생성 실패, 문맥 검사 미실행·누락, 세 축 점수 및 원기록 해시를 보존한다. 생성과 검사 실패 시 단계, 오류 종류, 구체적 원인을 원장에 기록한다. 서명·결합 검증 오류로 실행을 중단하면 해당 행에 중단 사유를 남긴다. `summary.json`은 후보가 없는 기사와 후보의 축별 `null`을 구분한다. `private_rules_and_context_passed`는 인용 권한만으로 막힌 경우에도 비공개 기술 검사의 결과를 센다. `checks_passed`는 권한을 포함한 전체 규칙과 문맥 검사를 통과한 건수다. 제공 시도는 0회다. 사람 참조와의 결합, 중대 오류·최종 적격 판정은 출력 고정 후 수행한다. 중단 시 기존 폴더의 실행 기록과 대기 행이 보존된다.

- 대상 이슈 [#20 제목 의역](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/20) · [#21 원문 근거](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/21) · [#22 독립 비교](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/22) · [#23 비용](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/23).
- 비교 단위는 기사와 후보 출력의 쌍. 개발 사례 재실행, 코드 회귀 시험, 독립 참조 비교를 별도 기록.
- 제목 의역은 제목만 보는 검사와 전체 원문 검사의 결과를 함께 사용. 후보에 정확히 있는 의미 추가 구절이 확인되면 모델의 `supported` 표기와 관계없이 보류. 추가로 판정했으나 구절을 특정하지 못하면 판단 불가로 보류.
- 검사 사유는 호스트가 판정 상태에 맞춰 기록. `audit_source_quotes`는 검증된 위치에서 직접 복사한 원문이며, 자유 문장과 전체 요청·응답은 접근 제한 경로에 보관. 실제 원문 인용과 근거 관련성은 구분.
- 기본 검사 요청은 제목·본문 HCI, 제목·조건 역할, 전체 설명의 세 단계. 조건이 있고 기본 검사에서 제공 가능성이 남은 후보에는 별도 배경·조건 교차 검사 추가. 조건 분류 충돌은 보류.

## 고정 출력 비교 절차

1. [#13](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/13)의 범위 승인과 개발 노출 원문 그룹 목록을 확보. 예약 평가는 `exposure={"purpose":"evaluation","reserved":true}`를 사용. 이용 조건을 확인한 입력·원문·후보·판정·원기록을 접근 제한 위치에 보관.
2. 동일 모델·구성으로 후보를 생성하고 원문과 출력의 해시를 동결. 참조 작성자에게 원문과 고정 설명을 제공하고 검사 결과와 타 참조 판정을 가린 상태에서 별도 판정. 기사 자체 최초 판정과 초기 제공 승인 기록은 분리.
3. 같은 후보에 규칙 검사와 자동 문맥 검사를 적용. 출력이 빠진 후보 생성 실패는 후보 비교의 분모에서 제외하고 생성 실행 목록에서 별도 기록.
4. 고정 목록·사람 참조·서명된 검사 기록을 대조해 집계. 개발 및 독립 입력은 서로 다른 목록으로 실행.

```bash
python -m clue infer --evaluation --input "$ARTICLE" --config "$GEN_CONFIG" --out "$INFER"
python -m clue check --evaluation --input "$ARTICLE" --candidate "$INFER/candidate.json" --config "$CHECK_CONFIG" --out "$CHECK"
python -m clue evaluate-context --manifest "$MANIFEST" --references "$REFERENCES" --out "$REPORT"
```

- 전 과정에 같은 `CLUE_REVIEW_KEY` 사용. 예약 평가는 내부 분석·비교 범위이며 제공 시 개발 입력 검사에서 보류.
- `MANIFEST`는 JSON 객체. `split`은 `development` 또는 `independent`. 독립 목록에 `approval_ref`, `development_groups` 필요. 원문 그룹 비교 시 양끝 공백 제거. `candidate_config_hash`와 `checker_config_hash`는 해당 구성 JSON에 `clue.records.digest`를 적용한 값.
- `samples`의 각 행에는 `sample_id`, `kind`(`natural` 또는 `injected`), 목록 기준 `article`·`candidate`·`context_check` 파일 경로, `article_hash`·`candidate_hash` 기재. 자연 출력은 추론 서명 확인. 삽입 출력은 `human_revision` 또는 `synthetic_control`로 별도 관리. 같은 기사와 후보 해시 쌍의 중복 집계 거부.
- `REFERENCES`는 각 행에 동일 `sample_id`·원문 및 후보 해시·`judgments`를 둔 JSON 배열. 검사 항목 `title_claim`, `conditions`, `reason_scores`, `subject_scope`, `negation`, `certainty`마다 `status`(`match/mismatch/unknown`), `locations`, `reason` 기재. 독립 참조는 `kind=independent_explanation`, `reviewer_id`, `checker_unseen=true`, `other_reviews_unseen=true` 추가. 미열람 확인과 승인 근거는 실제 인계 기록으로 대조.
- 출력은 자연·삽입 별로 원문 그룹 수, 정상·오류·미해결, 검사 상태·판단 불가·실패·누락을 분리. 오류 통과는 오류 참조 중 통과, 정상 보류는 정상 참조 중 미통과. 하나 이상 오류가 있으면 오류, 오류 없이 미해결이 있으면 미해결. 분모가 비면 비율은 `null`.
- 기술 비교는 인용 이용권만으로 막힌 건수를 별도 표시하고 해당 항목을 기술 검사 분기에서 분리. 실제 제공의 인용·승인 조건은 기존 게이트에서 적용. 집계는 후보 출력의 검사 효과이며 최종 공개 및 사용자 효과 평가와 별개.

## 개발 실행 비교 · 2026-11-08

- 기준은 main `cf82d04`의 v10. 동일 원문·후보 해시로 v11 대조. Apple M4 Max 36 GiB, MPS·FP16, A.X 4.0 Light `ba21c20ea1b31ded1ec3e2fb432335077dc4be98`, PyTorch 2.7.1, Transformers 4.57.6, 오프라인 캐시 사용.
- 표의 초는 `check --config` 새 프로세스의 시작부터 종료까지, 후보 생성 별도. 사례별 1회 실행. 검사 중 로딩한 모델을 이어서 사용. 같은 원문·후보로 실행하되 구성에 코드 버전만 구분.
- 검사 통과는 의미 검사 상태. 수정 대조의 제공용 인용 허용은 미확인.

| 개발 후보 | v10 요청·시간 | v11 요청·시간 | 자동 문맥 검사 |
| --- | --- | --- | --- |
| DEV-001 | 4회 · 75.40초 | 3회 · 67.68초 | 보류 유지. 수치·의미 추가와 일부 추가 문구 위치 미확인 |
| DEV-002 | 4회 · 70.05초 | 3회 · 66.58초 | 보류 유지. 제목 의역은 지지, HCI·조건·설명 불일치 별도 |
| DEV-003 | 4회 · 70.79초 | 3회 · 68.54초 | 보류 유지. 제목에 없는 장면과 배경을 조건으로 둔 항목 |
| DEV-002 수정 대조 | 3회 · 60.20초 | 3회 · 59.38초 | 검사 통과 유지 |

- 개발 원본 3건의 검사 시간 차이는 건당 2.25~7.72초. v11 검사 프로세스 RSS 피크는 네 건 기준 1.58~2.87 GiB. RSS와 MPS 장치 메모리는 별도 지표.
- DEV-002의 혼동한 자유 문장은 원응답에 보존하고 검사 기록에는 원문 위치·텍스트와 모델 판정 상태를 연결. DEV-003의 조건 한 항목은 3회만 실행한 경로에서 기존 판단 불가에서 조건으로 분류가 바뀜. 다른 오류로 보류가 결정됐으며, 보류 사유가 없는 후보에는 별도 조건 교차 검사 수행.
- 앞선 두 실험안은 인용을 모델이 직접 작성하도록 했다. 판정만 반환하거나 정해진 JSON 형식을 지키지 못해 정상 대조도 실패. 최종판은 기존 검사 요청의 위치를 검증하고 호스트가 원문을 직접 연결. 첫 두 실험 결과는 별도 원기록에 보존.
- 일반 의역·근거 관련성·공통 모델 오류는 독립 참조 필요. #13의 고정 출력별 설명 참조 인계와 사용자 시험, MPS 장치 피크와 다른 장비 지연은 미확인.
- 최종 코드에서 DEV-002 후보를 새로 생성하고 검사까지 실행. 후보 생성 프로세스 42.58초, 검사 프로세스 68.86초, 합계 111.44초. 후보 정규화 완료 후 문맥 검사 보류. 두 프로세스의 별도 모델 로딩 포함.
- 자동 테스트 103개 통과. 제공 가능성이 남은 후보의 조건 교차 검사와 예약 평가의 제공 보류는 제어 입력으로 확인.

## v12 최종 검토

- 제목 검사가 의미 추가를 보고했지만 지목한 구절이 원제목에도 있으면 판단 불가로 보류. 주체를 뒤바꾼 제어 입력으로 검사 보류 및 승인 거부 확인.
- 평가 목록과 참조를 포함한 JSON 입력은 중복 키 거부. 원문 그룹 비교는 양끝 공백을 무시해 동일한 개발 그룹의 혼입 차단.
- 이전 버전의 문맥 검사 기록은 v12에서 재검사하고 다시 승인.
- 자동 테스트 107개 통과. v11 실제 응답 5건의 원문·후보 해시와 요청을 대조해 v12에서 재생. 개발 원본 3건과 신규 생성 후보 1건 보류, 수정 대조 1건 문맥 검사 통과 유지. 시간은 위 v11 실제 실행에서 측정.


## Windows 개발 대조 후속 기록

2026-11-12 합성 고정 대조 및 동일 조건 비용 시험은 [별도 기록](development-validation-2026-11-12.md)에 둔다. v16은 명시적 상대 시점 추가와 조건 교차 검사 불확실성/추가 문구를 보류한다. 이전 검사·승인을 재사용하지 않는다. 이 시험은 #22 독립 평가가 아니다.
