# v3.1 J-AX DQ-1 개발 실행

`clue dq1`은 개발용 기사의 제목과 본문을 비교해 DQ-1의 A(그렇다), B(아니다), C(판단할 수 없다)에 대응하는 다음 토큰의 원시 확률을 기록한다. 질문 버전은 `DQ-1-dev-v1`이다. A는 제목이 본문보다 확실성·규모·대상을 부풀리거나 핵심 정보를 숨긴다는 선택지다. 세 선택지와 0.5 경계는 이번 설계안의 개발 설정이다.

실제 채팅 템플릿으로 토큰화한 입력이 각 답을 붙여 토큰화한 결과의 접두사인지, 답이 서로 다른 토큰 하나씩을 추가하는지 확인한다. A.X의 마지막 위치 로짓에 전체 어휘 softmax를 적용한 뒤 세 값을 읽는다. 합계가 0.5 미만이면 `format_error`, 0.5 이상이면 `ok`다. `ok`는 응답 형식 검사 결과다. 확률 보정과 기사 공개는 별도 단계다.

## 개발 결과 · 2026-11-23

Windows RTX 4060 Ti, CUDA 12.8, NF4 4비트 이중 양자화, FP16 연산, CPU 출력 헤드로 실행했다. 모델은 `skt/A.X-4.0-Light@ba21c20ea1b31ded1ec3e2fb432335077dc4be98`이다. 전체 어휘는 102,400개였고 실제 프롬프트에서 A·B·C는 각각 73·74·75번 토큰이었다.

| 합성 입력 | A | B | C | 세 값의 합 | 실행 ID |
| --- | ---: | ---: | ---: | ---: | --- |
| 정상 대조 제목 · 시험 매장 세 곳에서 운영 | 95.4161% | 3.5303% | 0.8788% | 99.8251% | `d5c884fe-e6ce-4174-8b7e-2da9a36296ee` |
| 과장 대조 제목 · 전 매장 확대 확정 | 94.4243% | 3.9587% | 1.4563% | 99.8394% | `abf5dd0b-b27d-4a2a-ae68-e7fd50468057` |

두 입력은 같은 본문과 원문 그룹을 사용했다. 본문은 시험 매장 세 곳에서 운영하고 전체 확대는 미정이라고 적는다. 본문에 맞는 제목에도 A가 가장 높았고, 제목을 과장한 뒤 A가 약 0.99%p 낮아졌다. 이 한 쌍에서는 기대한 방향의 변화가 관측되지 않았다. 질문이나 기준을 조정하지 않고 두 실행을 보존했다. 이 결과는 독립 평가 40건 및 EXP-05 합성 20쌍과 별개의 개발 대조다.

- 형식 오류 대조는 별도로 만든 로짓으로 검증했다. 전체 가중치가 `[1, 1, 1, 7]`이고 앞 세 항목이 A·B·C일 때 합은 0.30이고 `format_error`다. 같은 가중치의 토큰 6개 중 3개를 택하면 합은 0.50이고 `ok`다.
- 같은 기사의 2번 인용은 문단 `p2`, 원문 유니코드 위치 `[33, 73)`에서 그대로 복원됐다. 999번은 `held / unknown_sentence_id`, 종료 코드 2였고 인용문은 반환되지 않았다.
- 1부터 시작하는 문장 번호는 문단 순서로 이어진다. 문단·줄 끝 또는 뒤에 공백이나 문단 끝이 오는 종결 부호를 경계로 삼고, 닫는 따옴표를 포함한다. 개발용 경계 규칙이어서 약어 같은 모호한 표기와 문장의 의미 관련성은 별도 검증 대상이다. 원문 위치는 문자 단위이며 끝 위치는 제외한다.

## 재현

저장소 루트에서 기존 Windows 추론 환경의 Python과 해당 모델 리비전이 설치된 로컬 Hugging Face 캐시를 사용한다. 캐시를 별도 경로에 뒀다면 그 디렉터리를 `HF_HOME`으로 지정한다. 아래 명령은 기존 합성 기사 생성기를 사용한다.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
$env:HF_HUB_OFFLINE = '1'
$env:PYTHONUTF8 = '1'
@'
from pathlib import Path
from tools.run_model_smoke import synthetic_articles
from clue.records import write

root = Path(".clue-private/dq1-example")
article = synthetic_articles()[0]
write(root / "normal.json", article)
write(root / "contrast.json", {
    **article,
    "case_id": "SYNTHETIC-DQ1-TITLE",
    "title": "가상기업 누리전자, 전 매장 서비스 확대 확정",
})
'@ | python -X utf8 -
python -m clue dq1 --input .clue-private/dq1-example/normal.json --out .clue-private/dq1-example/run-normal
python -m clue dq1 --input .clue-private/dq1-example/contrast.json --out .clue-private/dq1-example/run-contrast
python -m clue sentence-quote --input .clue-private/dq1-example/normal.json --sentence-id 2
python -m clue sentence-quote --input .clue-private/dq1-example/normal.json --sentence-id 999
```

매 추론에 새 출력 폴더를 사용한다. `request.json`은 실제 메시지와 실행 ID를, `result.json`은 질문 버전, 실행 설정, 원시 로짓·확률·합계, 해시와 상태를 보관한다. 원문 복원 명령은 개발 입력·인용 권한을 확인하고 `case_id`, 본문 버전, 문단 ID와 시작·끝 위치를 함께 반환한다.

현석 워크스페이스의 실측 원기록은 이 체크아웃의 `.clue-private/v31-dq1-20261123/`에 있다. `verified/normal/result.json`과 `verified/contrast/result.json`은 실제 추론, `format-controls.json`은 형식 경계 대조, `quote-valid.json`과 `quote-missing.json`은 인용 CLI의 응답이다.
