# 투자 기사 한 건의 최초 표시와 수정 후 재검사

기사의 버전이 바뀌면 이전 설명을 즉시 내린다. 수정본에서 근거 검사를 마치고 새 승인을 받은 경우에만 독자에게 다시 표시한다. 본선 시연은 Phase 1 사람 사전 승인 조건을 따른다.

## 원장 운영 시 확인할 세 가지

- **기사 수정 통지**. 기술 담당자가 기사 ID와 새 버전 및 현재 분석 해시(`--previous`)를 보내면 본문이 아직 없어도 옛 설명 철회. `receive`로 받은 새 해시를 사용해 같은 버전의 완성본을 `live` 또는 `ingest`로 재접수한 뒤 검사 및 새 승인.
- **지연된 감사 판정**. `audit-draw`가 전달한 각 기사의 `audit_id`를 해당 `audit-label --record` JSON에 그대로 기입. 같은 기사에 여러 표본이 있거나 추출 후 분석이 바뀌면 ID 필수. 기존 형식은 현재 분석에 대응하는 표본이 정확히 하나일 때만 사용 가능.
- **정책 변경 후 대기열**. `queue`와 적체 기준은 현행 정책의 검토 대기 건을 집계. `queue --reprocess`는 이전 정책에서 처리 중이던 기사의 버전과 해시를 반환. 파급력 범위가 변경되어 검토할 수 없는 건도 재처리 대상. 부분 중지를 해제한 뒤 그 해시를 `--previous`로 사용해 새 접수와 검사 및 승인 진행. 중지 중에도 영향 없는 범위의 검토는 계속 가능.

## 대회 시연 재현

저장소 루트에서 실행한다. 데이터 파일과 역할 키는 새 로컬 폴더에 저장한다.

```sh
python -m pip install -e '.[test]'
python -m clue demo --out .clue-private/article-lifecycle
python - <<'PY'
import json
from pathlib import Path

report = json.loads(Path(".clue-private/article-lifecycle/demo.json").read_text())
for step in report["steps"]:
    if step["case_id"] == "A":
        print(step["step"], step["version"])
        print(step["detail_screen"])
PY
```

| 같은 기사 A의 시점 | 독자가 볼 수 있는 내용 | 확인할 기록 |
| --- | --- | --- |
| 최초 검사 후 승인 전 | 제목과 원문 경로 | 근거 펼침 없음 |
| 최초 승인 후 | 제목의 대출 금리 인하 주장을 지지하는 인용 | 버전 1의 검토와 표시 기록 |
| 수정 본문 접수 직후 | 이전 설명의 철회 사유와 시각 | 버전 2를 접수하는 순간 이전 인용 숨김 |
| 수정본 검사 후 승인 전 | 같은 철회 안내 | 재검사만으로 새 인용을 제공하지 않음 |
| 새 승인 후 | 금리를 인하하지 않았다는 수정 본문의 반박 인용 | 버전 2의 새 검토와 표시 기록 |

- `demo.json`의 `list_screen`과 `detail_screen`은 각 단계에서 독자용 조회를 실행한 화면. `trace`에는 접수와 검토 및 표시 당시의 버전·해시·순서 보존.
- 한 번도 설명을 제공하지 않은 기사는 수정돼도 과거 철회 안내 없음. 같은 버전 번호에 서로 다른 본문이 들어오면 그 버전을 격리. 저장 본문 복사본을 숨기고 원 뉴스 서비스 조회 경로 유지.
- 위 명령은 기존 역할을 스크립트로 실행하고 모델 응답을 주입한 소프트웨어 시연. 실제 사람 판정 및 검토시간과 구분.

## 실제 모델 및 자료

- 기사 범위는 민건님이 인계한 비봉인 투자 기사. AI-Hub 선택 분할의 `SEL35-002`와 `SEL35-012`, #57 기존 회귀 자료 중 연기금 펀드와 기업 투자 추진 기사를 사용. 네 입력의 `local_inference=true`, `quotation=false` 유지. [#35 자료 인계](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/35) · [#57 회귀 자료 인계](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/57)
- 실물 가중치로 표시·수정·재승인을 확인하는 대조는 저장소의 기존 `LAB-loan`과 `LAB-revision`. 같은 기사 ID로 연결하며 인용 허용된 합성 대출 금리 자료만 사용. [투자 분야 합성 대조](../../../tools/article_study/synthetic_probes.json)
- GPU 실행은 `clue live`와 같은 `Runtime.live` 진입점, [고정 Phase 1 설정](article_phase1_crt.json), 대회 A100 사용. 기사별 원응답·본문·원장·키는 비공개 보관. 재현한 상태, 실패 사유 및 실행 지문은 [#77 시험 기록](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/77)에서 확인.
- 승인·수정·재개가 동작하는지 보는 기능 시험. 투자 기사 전반의 인용 정확도, 독자 이해도, 외부 자동 공개는 별도 검증 대상.

### 12월 3일 대회 A100 실측

| 입력 | 실행 결과 | 독자 화면에 반영된 이유 |
| --- | --- | --- |
| 연기금 펀드 기사와 주식형 ETF 기사 | 2건 모두 인용 검사 통과 후 표시 요청 거부 | 인계본의 인용 권한이 없어 설명 보류 |
| 기업 투자 추진 기사 | 인용 후보 생성 단계 보류 | 제목에서 분리한 주장은 1개였으나 A.X가 2번 주장을 가리켜 근거 연결 실패 |
| 목표주가 기사 | 근거 검사에서 보류 | 지지 인용에서 제목 속 발언자를 확인하지 못함 |
| 대출 금리 합성 기사 1건의 두 버전 | 최초 지지 인용 표시 → 수정 접수 즉시 철회 → 구버전 승인 거부 → 새 승인 후 반박 인용 표시 | 두 버전 모두 실제 모델 검사 통과. 권한을 갖춘 검토자 역할을 시험 스크립트가 수행 |

검토 전에는 두 버전 모두 인용이 숨겨졌다. 수정 후에는 원문 버전 변경 사유와 철회 시각을 조회할 수 있었다. 외부 자동 공개 권한은 부여하지 않았다. 이 실행의 원장 이벤트는 46개이며 결과 파일의 SHA-256은 `5176d06c5d2dffc40b81b0d2e9cba671dd55af3617752d136d0aeae922a98c79`이다.

### 팀 내부 GPU 재현

허용 입력과 로컬 가중치를 보유한 팀원은 대회 GPU에서 다음 순서로 실제 기사 한 건을 확인할 수 있다. `ARTICLE`은 위 인계본의 권리와 버전을 보존한 기사 JSON 한 건, `AX`·`NLI`·`CITATION`·`ARTICLE_MODEL`은 고정 가중치 디렉터리다.

```sh
run=.clue-private/phase1-article
python -m clue init --out "$run"
python -m clue configure --db "$run/ledger.sqlite" --key "$run/lead.key" \
  --phase 1 --crt docs/final_round/evidence/article_phase1_crt.json
python -m clue live --db "$run/ledger.sqlite" --key "$run/tech.key" \
  --article "$ARTICLE" --ax-dir "$AX" --nli-dir "$NLI" --citation-nli-dir "$CITATION" \
  --article-judge-dir "$ARTICLE_MODEL" --device cuda --raw-out "$run/model.json"
python -m clue list --db "$run/ledger.sqlite"
```

수정본은 같은 기사 ID와 새 소스 버전으로 접수하며 `--previous`에 현재 분석 해시를 전달한다. 검토자는 `blind` 조회 후 `review`의 `lock`, `reveal`, `decide` 순서로 새 해시에 판단을 남긴다. 인용 불허 기사에서는 승인 시도 후에도 원 뉴스 서비스 조회 경로만 유지된다.

## 100건 확장 시험

민건님이 선별한 투자 기사 100건과 인용 허용 합성 대조 100건에 대해 최초본과 수정본을 대회 A100에서 각각 새로 실행했다. 실기사의 근거 검사 통과는 최초 10건과 수정 후 9건이었다. 합성 기사의 최초 표시 50건은 수정 접수 즉시 모두 철회됐고 그중 12건은 새 승인 후 다시 표시됐다. [기사별 처리와 한계](ARTICLE_LIFECYCLE_100.md) · [집계 원자료](article_lifecycle_100.json)
