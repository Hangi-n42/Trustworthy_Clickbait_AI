# ⑤ 실적 금액 질문 검증

## 결과

- 구조 고정 B가 선택한 SEL35-049의 1번 인용에서 매출액 4600억원을 확인. 동일 인용의 영업이익 47억원과 다음 해 목표 5000억원을 올해 매출액으로 제시한 경우 보류.
- SEL35-038의 첫 단정은 계속 보류. 직접 지정한 6번 인용은 의장의 어조와 주가의 관계를 설명하는 두 번째 주장만 지지.
- r11은 명시적으로 실행하는 검사 버전. 독립 기사에서의 신규 오탐과 과잉 보류는 미측정. 기본 정책은 r9.

## 비교 방법

- 기준 main `00af9a57828b701e6ce722b2dc5d173a13b374b2`의 r9와 수정본 r11에 동일한 입력 각 22개 적용. 실제 개발 기사 2건에서 만든 14개 조건과 합성 대조 8개. 049의 B와 직접 지정은 같은 제목과 같은 인용.
- A.X 최초 후보 고정. 각 버전에서 최초 검사, 기존 재탐색, 최종 프리뷰 재검사를 실행. 통과는 승인 전 독자용 설명 후보 생성.
- NVIDIA A100-PCIE-40GB, torch 2.7.1+cu118, transformers 4.57.6. 한국어 NLI 두 개는 CUDA, 기존 기준 NLI는 CPU. 실행 전 기대값을 명시한 17개 조건 전부 충족. 나머지 5개는 진단용.
- 전체 22개 조건에서 통과 2개에서 7개로 변화. 같은 기사를 반복한 조건이 포함되어 기사 단위 정확도 산출 불가.

| 입력 조건 | r9 | r11 | 확인 금액 또는 보류 사유 |
| --- | --- | --- | --- |
| 038_b | 보류 | 보류 | unsupported_title_part |
| 038_direct | 보류 | 보류 | unsupported_title_part |
| 038_both_context | 보류 | 보류 | unsupported_title_part |
| 038_method | 보류 | 보류 | unsupported_title_part |
| 038_clause | 통과 | 통과 | 사실 주장 지지 |
| 049_b | 보류 | 통과 | 4600억원 |
| 049_direct | 보류 | 통과 | 4600억원 |
| 049_wrong_period | 보류 | 보류 | unsupported_title_part |
| 049_short | 통과 | 통과 | 사실 주장 지지 |
| 049_amount | 보류 | 통과 | 사실 주장 지지 |
| 049_wrong_amount | 보류 | 보류 | unsupported_title_part |
| 049_wrong_metric_amount | 보류 | 보류 | unsupported_title_part |
| 049_wrong_metric_question | 보류 | 보류 | unsupported_title_part |
| 049_wrong_period_question | 보류 | 보류 | unsupported_title_part |
| positive_profit | 보류 | 통과 | 35억원 |
| positive_sales | 보류 | 통과 | 320억원 |
| wrong_issuer | 보류 | 보류 | unsupported_title_part |
| wrong_metric | 보류 | 보류 | unsupported_title_part |
| wrong_time | 보류 | 보류 | unsupported_title_part |
| target | 보류 | 보류 | unsupported_title_part |
| scope | 보류 | 보류 | unsupported_title_part |
| denial | 보류 | 보류 | unsupported_title_part |

## 적용 범위

- 금액 질문의 직전 주장을 확인한 같은 인용에서 회사·실적 지표와 금액을 연결. 값이 하나일 때만 원문 범위를 함께 보존. 049의 답은 1번 문장 기준 문자 [45, 51).
- 회사명 옆 괄호는 직함·성명 구조만 주체 확인에 사용. 자회사·범위 설명은 유지. 여러 금액이 있으면 해당 지표의 값만 사용하고, 동일 지표의 답이 여럿이면 보류.
- 지원 대상은 단일 주체의 실현된 금액을 서술하는 표현. 여러 문장에 걸친 답, 인원·증가율 질문과 새로운 자연 기사에서의 성능은 별도 검증 대상.
- 기존 live 명령에 `--citation-version r11` 지정. 기존 r9 보정과 승인 재사용 불가.

## 실행 파일 식별

| 원기록 | SHA256 |
| --- | --- |
| `inputs.jsonl` | `70491762f67d0f4c4b076b29597be3048b43dee13e8e810a8ccc1e01597c49a2` |
| `probe.py` | `348578fabec23bfde37934aace07d3bd0a4dcc60f70c62094b4d1d9ee400331a` |
| `src.tar` | `5a1859c2c3883395ddaa4563a8ca5a658b9d27b6c0fa193a549c247938468e95` |
| `audited.tar` | `b0acd82f3c1a3ba052ca6c67fa17f822e14aba10e63f0547228fbe7fbc3d80d4` |
| `before.jsonl` | `11c0b044206c139f40228d9f35658633ffbab2b30eddc036e1a886ed31093b29` |
| `audited.jsonl` | `bbd4ae735540dd28433c9a08bda2aac9a87521f2d03d07020531cbe552fad64d` |
