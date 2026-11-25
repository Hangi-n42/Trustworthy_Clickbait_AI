# DQ-7 인용 근거 검사 · 2026-11-25

개발용 `clue dq7`은 기사에서 지정한 문장을 그대로 복원해 전제(premise)로 쓰고 제목을 가설(hypothesis)로 쓴다. NLI 모델이 반환한 지지(entailment)·반박(contradiction)·중립(neutral)의 세 확률을 보존한다. 중립에는 제목과 무관한 문장과 주제는 같지만 결론을 뒷받침할 수 없는 문장이 모두 포함된다. 이번 버전의 판정 단위는 인용 한 문장과 제목 전체다.

## 합성 기사 실행

모든 사례의 제목은 “가상기업 누리전자는 새 매장을 열었다.”이다. 먼저 개발자가 네 가지 대조 문장과 기대 관계를 저장한 뒤, 같은 고정 모델로 한 번씩 실행했다. 백분율은 세 클래스에 대한 모델 출력이다.

| 인용 원문 | 실행 전 기대 | 모델의 최상위 관계와 확률 |
| --- | --- | --- |
| 누리전자는 새 매장을 열었다. | 지지 | 중립 98.54% |
| 누리전자는 새 매장을 열지 않았다. | 반박 | 반박 85.44% |
| 가상도시의 기상대는 내일 비가 내릴 것이라고 예보했다. | 중립 | 반박 76.40% |
| 누리전자는 신규 매장에 쓸 간판 디자인을 공개했다. | 중립 | 반박 83.00% |

첫 네 대조에서 기대와 일치한 건은 명시적 부정 1건이었다. 첫 대조의 인용에는 제목에 있는 ‘가상기업’ 수식어가 없다. 결과를 본 뒤 **제목을 한 글자도 바꾸지 않은 동일 문장**을 추가 대조했더니 지지 99.44%였다. 추가 대조는 최초 네 건의 집계에서 분리했다. 이 관찰만으로 수식어가 오류의 원인이라고 판단할 수 없다. 한국어 실제 기사 성능과 자동 승인 기준은 미확정이다.

별도 입력에서 없는 999번 문장은 `held / unknown_sentence_id`로, 토큰화 후 2,421토큰인 쌍은 `failed / pair_exceeds_512_tokens`로 끝났다. 두 경우 모두 관계 및 확률 출력이 없었다. #31 동결 실행은 기존 A.X와 `ax-context-v18`을 사용하며 이 개발 명령과 별개다.

## 재현

독립 모델 후보로 MIT 라이선스의 다국어 MiniLMv2-L6 NLI를 선택했다. Windows CPU의 PyTorch와 Transformers로 추론했다. 모델 카드는 XNLI 15개 언어와 영어 학습을 설명하며 한국어 투자 기사 검증 수치는 제시하지 않는다. [고정 모델 카드](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/blob/0a71e92a985b6e1ad1828cf67ce9c459639c1dca/README.md)

- 모델 리비전 `0a71e92a985b6e1ad1828cf67ce9c459639c1dca`
- `model.safetensors` 파일 SHA-256 `91b323ccf247ec1e3b5925d566230bae7c52de8147e6062b42e250089a3fc80b`. 로컬 사본과 배포자 메타데이터에서 일치했다.
- 실행 원기록은 개발 체크아웃의 `.clue-private/v31-dq7-20261125/`에 있다. `expected.json`은 최초 기대값, `identity-expected.json`은 사후 추가 대조다. 각 `run-*/result.json`에 실행 ID·상태를 기록하고, 추론에 성공한 건은 원문 위치·제목·해시·세 확률을 함께 기록한다.

기존 개발 환경에서 아래 명령으로 고정 파일을 먼저 준비한다. 기사 입력에는 추론과 인용이 허용된 개발 자료를 사용한다. 입력 JSONL은 `--case-id`로 기사를 지정한다.

```powershell
$env:HF_HOME = Join-Path (Get-Location) '.clue-private/dq7-model-cache'
hf download MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli --revision 0a71e92a985b6e1ad1828cf67ce9c459639c1dca --include config.json model.safetensors tokenizer.json tokenizer_config.json special_tokens_map.json sentencepiece.bpe.model README.md
$env:HF_HUB_OFFLINE = '1'
$env:PYTHONPATH = (Resolve-Path src).Path
python -m clue dq7 --input $developmentArticle --sentence-id 1 --out $newPrivateDirectory
```

각 대조를 재현하려면 같은 개발 기사 양식에 표의 제목·인용 한 문장을 넣고, 본문 버전과 문단 위치를 새 본문에 맞춰 생성한다. `scored`는 확률 산출 성공을 뜻한다. 이 명령은 사용자 제공이나 사람 승인을 호출하지 않는다.
