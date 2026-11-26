# 같은 기사에서 정책의 차이를 검증하는 실행 계약

## 민건님이 먼저 준비할 자료

- **분할 원장**　원문 그룹, 기사 ID·버전, 보정·선택·봉인 용도, 이전 열람 여부. 원문과 변형본은 같은 그룹. 이번 개발 36개 그룹은 봉인에서 제외.
- **독립 참조**　정상 또는 제목 변형 정답 `y`, 독립 파급력 `istar`, 출처와 판정자·시각·열람 기록. P2 전용은 `p2_only`로 구별. 원문 라벨이 독립 I*까지 제공하지 않음.
- **대조할 사람 기록**　기사마다 `human`은 AI와 검토 요청 사유 미열람 상태의 사람 단독 판정, `c5`는 원문 최초 판정 잠금 후 AI를 본 검토 결과. 각자 다른 담당자와 원기록 경로 기록. 공통 독립 자료가 부족한 기사는 관측 가능한 라우팅만 별도 보고.
- **시간 원장**　같은 단위의 도착·마감·실제 결정 시점과 시간대별 실측 검토 예산. 검토·제2검토·근거 보완 시간을 합산한 요구 인력분에 감사·미처리 업무 반영. 통제 시연의 가상 시간과 별도 보관.

## 선택과 봉인을 실행하는 순서

1. 팀장과 데이터 담당자가 대상 원문 그룹·사전 열람 제외·예산·관찰 기한·임계값 격자·우선순위·중지 요건을 고정. `clue freeze --record first.json --out first.freeze.json`으로 덮어쓰기 금지 원본 생성.
2. 추론 담당자가 정답 없는 기사로 모델 출력과 실패를 보존. 동일 출력을 두 정책에 재사용. 데이터 담당자가 해당 기사 버전과 독립 참조·실제 C5를 연결. 선택 자료에만 `clue policy-study --rows selection.jsonl --config search.json --out selection-result.json` 실행.
3. 예산 또는 악화 방지에 실패한 후보를 제외. 유효 후보가 없으면 그림자 상태 유지. 동결 대상 한 개와 비교 전용안 한 개를 고른 후 새 봉인 집합의 **입력 식별 지문**과 독립 참조 지문을 검증. 두 후보가 같으면 정책 한 개만 제출.
4. `clue freeze --record second.json --out second.freeze.json` 후 `clue seal --vault private-vault --first first.freeze.json --second second.freeze.json --rows sealed-joined.jsonl --policies pair.json --budget budget.json`으로 고정 후보를 한 번 평가. 동일 보관소에 이미 사용된 원문 그룹은 다음 시험에서 거부. 결과·사유·동시 상한과 원장 보존.
5. 효과 확인 후 비공개 범위 승인 검토는 별도 단계. 실제 역할 권한으로 `clue attest`에서 고정 자료로 저장 결과를 재계산하고, `clue authorize`에서 권한 세대·범위·만료·감사 기한·노출 한도 등록. 보정값, 독립 검증, 감독·복구 근거가 부족하면 권한 미발급. 외부 운영 단계는 거부.

## 파일 필드

| 파일 | 필수 구조 또는 생성 방식 |
|---|---|
| 입력 행 | `case_id, version, group, window, arrival, deadline, run_fingerprint, signals`. `signals`는 해당 CRT로 계산한 `p, alt, impact, flags`. 채점 정답이 라우팅 필드로 흘러가지 않도록 별도 보관 후 결합 |
| 채점 행 | 위 행에 `y, istar, p2_only, rights, evidence_ok, audit_minutes, human, c5, provenance` 연결. `human, c5`에 `action, minutes, finished, valid, history` 기록. `history`는 실제 프리뷰 최초·이전 공개 시각 목록. 실제 이력 없는 예측은 협업 실측으로 입력 불가 |
| 독립성 | `provenance.y_source, h_actor, c5_actor, h_blind, c5_locked_before_ai, source_independent`. 참조·h·C5 근거는 별도 원장 링크 보관. 프로그램은 입력한 원기록의 진실성과 개인별 실제 미열람을 대신 입증하지 못함 |
| 탐색 설정 | `budget`에 시간대별 가용 인력분, `grid`에 후보 값 목록, `fixed`에 고정 대조 임계값, `cost_weights`에 비교 전용 FP·FNH·FNL·H 가중치, `seed, replicates`에 그룹 재표집 설정. 예산·가중치는 팀이 사전에 확정 |
| 기준 1차 | `protocol, budget, exposed_groups, reference_digest`. 참조 담당자가 `clue.evaluation.seal_reference`로 기사 ID·버전·정답·독립 등급 지문을 생성. `protocol`에 사전 결정서와 시각·해시 연결 |
| 기준 2차 | `first, inputs, run_fingerprint, policies, candidate, comparator, crt, scopes`. `inputs`는 `seal_inputs`의 정답·출력 제외 식별 지문. `first`는 1차 봉투 지문, `policies`는 같은 순서의 정책 목록 지문, `crt`는 실제 적용 CRT 전체 지문 |
| 환경 변화 | 초기 분할과 겹치지 않는 A·B·C 그룹에 `label_available` 부여. `clue environment-study`로 동일 안전 관문을 적용해 고정·중지만·재선정 그림자 경로 비교. B에서 재선정한 후보를 C 확인 전에 공개할 수 없음 |

실행 가능한 합성 입력과 두 정책의 다른 선택은 [정책 대조 코드](../../../tools/policy_control.py)와 [시험 결과](./policy_control.json)에서 확인 가능.
