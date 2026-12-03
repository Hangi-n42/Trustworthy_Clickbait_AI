# A.X 최초 인용의 역할과 개수

## 비교 설계

| 구성 | 모델에 보여주는 예시 | 묻는 질문 |
| --- | --- | --- |
| 현행 A | 지지 한 개를 담은 JSON 형식 예시 | 현재 ④의 최초 응답과 최종 검사 결과는 무엇인가 |
| 지지 예시 대조 | B와 같은 역할 지시와 같은 형식의 가상 예시 네 개. 모두 지지로 끝남 | 예시 수와 지시를 맞춰도 예시 역할에 따라 출력이 달라지는가 |
| 역할 B | 지지, 같은 사건의 반박, 부정형 제목의 지지, 근거 부족 | 같은 문장을 지지와 반박 중 어느 쪽에 놓는가 |
| 최소 인용 C | B에 중복 설명을 줄이는 예시와 두 문장이 함께 필요한 예시 추가 | 근거 누락이나 역할 뒤집힘 없이 과다 지목을 줄이는가 |

- 입력은 매번 동일한 제목과 번호 붙인 전체 본문. 모델 가중치, 생성 길이, ⑤의 검증 규칙과 권한 동일. 역할 재분류 기능 미사용.
- 첫 지목, 누락된 주장 재질문, ⑤ 검사 통과를 따로 계수. 기사 전체 과다 지목은 최초로 출력한 지지 또는 반박 중 서로 다른 번호가 세 개 이상인 경우. 여러 주장에 같은 번호가 반복되면 한 번만 집계.
- SEL35 비봉인 최초본 100건은 원문 길이와 지목 수, 보류 변화를 확인하는 자료. 이 100건에는 주장별 인용 정답이 없음. 기술 프리뷰의 증감만으로 기사 이해도나 인용 정확도 판정 불가.
- 이전 투자 합성 최초본 100건은 명시적 반박 60건, 지지 20건, 근거 부족 20건. 별도 작성한 32건은 네 사건에 반복 설명, 직접 부인, 부정형 제목, 다른 회사나 기간, 미확정, 두 문장 필수, 두 주장에 서로 다른 역할 부여를 적용한 구성 대조.
- 두 합성 집합의 정답은 구성 시 지정. 실제 투자 뉴스에 대한 독립 사람 판정과 구분. 봉인 시험 자료 미사용.
- A와 B는 지시와 예시가 함께 변경됨. 지지 예시 대조와 B 비교도 내용 및 일부 문장 길이 차이를 포함하므로 과거 오류 원인의 단독 인과는 확정 불가.

## 채택 기준

- 역할 B는 A 대비 최초 반박 복구 증가, 새로운 잘못된 반박 없음, 정상 지지·근거 부족 대조 유지, 새로운 길이 초과·형식 실패 없음.
- 최소 인용 C는 B 대비 실기사 최초 과다 지목 감소, 줄어든 사례 중 완전한 비어 있지 않은 후보 확인, 필수 인용과 지지·반박 보존. 지목 수를 맞추려고 빈 답을 늘리거나 필요한 조건을 잃으면 채택 보류.
- 동일 기사의 증감과 검사 이전·이후를 따로 보고. 프롬프트를 바꾸면 모델 지문이 달라져 기존 승인 재사용 불가.

## 재현

- 프로필과 예시 원문은 [선택 프롬프트](../../../src/clue/evidence_prompts.py), 기준선은 [기존 선택기](../../../src/clue/models.py)에서 확인.
- 권한이 있는 환경에서 기존 라이프사이클 시험의 입력 해시를 검증해 최초본을 준비. 판정 참조는 채점 환경에 보존하고 A100에는 `articles.jsonl`만 전달.

```bash
PYTHONPATH=src python tools/article_study/prepare_prompt_trial.py \
  --historical "$LIFECYCLE_INPUT" --out "$PRIVATE/freeze"

for profile in baseline support_only roles minimal
do
  PYTHONPATH=src python tools/article_study/evidence_prompt_trial.py \
    --input "$PRIVATE/freeze/articles.jsonl" --out "$PRIVATE/runs/$profile" \
    --profile "$profile" --code "$GIT_REV" --ax-dir "$AX" --nli-dir "$NLI" \
    --citation-dir "$CITATION" --article-dir "$ARTICLE_MODEL"
done

PYTHONPATH=src python tools/article_study/grade_evidence_prompts.py \
  --input "$PRIVATE/freeze/articles.jsonl" --reference "$PRIVATE/freeze/reference.json" \
  --runs "$PRIVATE/runs" --out "$PRIVATE/summary.json"
```
