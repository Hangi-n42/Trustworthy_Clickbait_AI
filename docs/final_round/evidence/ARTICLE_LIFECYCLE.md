# 투자 기사 한 건의 최초 표시와 수정 후 재검사

기사의 버전이 바뀌면 이전 설명을 즉시 내린다. 수정본에서 근거 검사를 마치고 새 승인을 받은 경우에만 독자에게 다시 표시한다. 본선 시연은 Phase 1 사람 사전 승인 조건을 따른다.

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
