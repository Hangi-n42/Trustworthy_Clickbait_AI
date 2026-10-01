# 클릭베이트 정의 및 판정 기준

- **문서 상태:** 프로젝트 공통 초기 판정 기준. 채택 승인 완료, 데이터 검증 미완료
- **버전:** v2.0
- **작성 기준일:** 2026-09-29
- **개정일:** 2026-10-01
- **적용 범위:** 뉴스·콘텐츠 제목과 본문을 이용한 클릭베이트 탐지, 데이터 라벨링, 모델 학습/평가, 오류 분석, 서비스 정책

- **채택 원칙:** IG·SE·HCI를 공통 판정축으로 사용. 판단 불가와 문제없음을 구분하고, 단일 축의 실질적 경계도 보존. 근거 없는 분석 결과는 미공개.
- **문서 역할:** 판정·라벨링 기준은 본 문서, 공개·권한·감독 정책은 [서비스 기획서](INVESTMENT_NEWS_SERVICE_PLAN.md)에서 관리. 판정 라벨은 공개 승인과 별개.

---

## 1. 문서 목적

이 문서는 프로젝트 전반에서 **클릭베이트(clickbait)를 동일한 기준으로 정의하고 판정하기 위한 공통 기준**을 제시한다.

본 문서는 다음 용도로 사용한다.

- 데이터셋 수동 라벨링
- LLM/분류 모델용 프롬프트 및 라벨 스키마 정의
- 모델 학습 및 평가
- 오류 분석 및 실패 사례 분류
- 결과 설명 및 리포트
- 서비스 정책에서 클릭베이트 판단 근거 제시

본 문서의 기준은 단순한 직관이나 표현 예시에 의존하지 않는다. 기존 클릭베이트 연구에서 반복적으로 다뤄진 **정보 공백(information gap), 과장·선정성(sensationalism/exaggeration), 제목–본문 불일치(headline–content incongruence)**를 프로젝트용 핵심 평가축으로 재구성한다.

단, 아래의 **3축 구조 자체가 학계에서 합의된 단일 표준 척도라는 의미는 아니다.** 클릭베이트 연구에는 하나의 보편적 표준 taxonomy가 존재하지 않는다. 본 프로젝트는 여러 연구에서 반복 검증·사용된 개념을 동일한 추상화 수준으로 정리하여 운영 가능한 기준으로 채택한다.

---

# 2. 프로젝트 공식 정의

## 2.1 Clickbait 정의

> **클릭베이트란 (1) 핵심 정보를 불필요하게 보류해 정보 공백을 만들거나, (2) 본문 내용의 중요성·감정적 강도를 과장 또는 선정적으로 표현하거나, (3) 본문의 핵심 주장·범위·결론과 불일치하는 기대를 형성하는 제목의 정보 제공 방식을 말한다. 작성자의 의도는 추정하지 않고 관찰 가능한 특성으로 판정한다.**

이를 프로젝트에서는 다음 세 평가축으로 분리한다.

1. **Information Gap (IG)** — 정보 공백
2. **Sensationalism / Exaggeration (SE)** — 선정성·과장
3. **Headline–Content Incongruence (HCI)** — 제목–본문 불일치

세 축은 중복 가능한 관찰 차원이며 각각 평가한다. 통계적 독립성을 전제하지 않는다. 같은 표현이 여러 축에 해당해도 사용자 위험을 중복 가산하지 않는다.

---

# 3. 핵심 원칙

## 3.1 클릭베이트와 거짓 정보는 동일하지 않다

다음 관계를 전제로 한다.

```text
Clickbait ≠ False Information
False Information ≠ Clickbait
```

- 사실인 내용도 정보 공백이나 과도한 과장을 이용하면 클릭베이트일 수 있다.
- 외부 사실 오류만으로 클릭베이트를 확정하지 않는다. 오류의 동기는 추정하지 않고, 관찰된 정보 공백·과장·제목과 본문의 불일치를 별도로 기록한다.

따라서 **외부 세계의 사실성(factuality)**과 **기사 본문에 대한 제목의 충실성(faithfulness)**을 구분한다.

### 프로젝트 기본 범위

본 프로젝트가 외부 팩트체킹 시스템을 별도로 사용하지 않는 경우:

- `본문과 제목의 관계`는 평가한다.
- `기사 전체가 현실 세계에서 참인가`는 판정하지 않는다.

예:

```text
제목: A기업이 파산했다.
본문: A기업이 파산 신청을 검토하고 있다.
```

→ 외부 사실확인 없이도 **Headline–Content Incongruence** 판정 가능.

반면,

```text
제목·본문 모두 A기업이 파산했다고 주장함.
```

→ 실제로 A기업이 파산했는지는 외부 근거가 없으면 본 클릭베이트 기준만으로 판정하지 않는다.

---

## 3.2 클릭 유도 의도(intent)는 직접 판정하지 않는다

많은 문헌에서 clickbait는 독자의 클릭을 유도하는 목적으로 설명된다. 그러나 제목만으로 작성자의 실제 심리적 의도를 직접 확인할 수는 없다.

따라서 프로젝트에서는 **작성자의 의도 자체를 독립 라벨로 추론하지 않는다.**

대신 관찰 가능한 제목·본문 특성을 평가한다.

```text
의도 추론 X
↓
관찰 가능한 정보 공백 / 과장 / 불일치 평가 O
```

---

## 3.3 표면적 표현만으로 클릭베이트를 확정하지 않는다

다음 요소는 클릭베이트에서 자주 관찰되는 **cue(단서)**일 수 있지만 그 자체가 클릭베이트를 의미하지 않는다.

- 물음표
- 느낌표
- 숫자형 제목
- 대문자
- “충격”, “놀라운” 등의 단어
- 2인칭 표현
- 지시대명사
- 짧거나 긴 제목

이들은 반드시 핵심 평가축과 연결해서 판단한다.

예:

```text
"왜 한국은행은 금리를 동결했나?"
```

질문형이라는 이유만으로 클릭베이트로 판정하지 않는다. 주체와 핵심 사건이 명확하고 본문이 질문에 직접 답한다면 비클릭베이트일 수 있다.

---

# 4. 평가축 1 — Information Gap (IG)

## 4.1 정의

> **제목이 독자가 기사 내용을 이해하는 데 필요한 핵심 정보의 일부를 불필요하게 비워 두어, 클릭해야만 의미가 완성되도록 만드는 정도.**

이는 기존 연구의 다음 개념을 포함한다.

- forward reference
- cataphora
- discourse deixis
- teasing
- ambiguity
- curiosity gap
- low concreteness / vague description

Blom & Hansen(2015)은 100,000개 온라인 뉴스 제목을 분석해 **forward-reference가 클릭을 유도하기 위한 반복적 장치로 사용됨**을 보였다. Scott(2021)은 definite referring expressions와 superlatives/intensifiers가 clickbait에서 통계적으로 과대표현되며 정보 공백 형성에 기여한다고 분석했다. Aubin Le Quéré & Matias(2025)는 8,977개의 실제 headline A/B experiment를 분석하여 headline concreteness와 클릭 행동 사이의 비선형 관계를 검증했다.

## 4.2 핵심 판정 질문

> 제목만 읽었을 때 독자가 **누가, 무엇을, 왜, 어떤 결과를 냈는지** 중 기사 이해에 필수적인 정보를 충분히 알 수 있는가?

## 4.3 주요 indicator

### A. Forward Reference

제목 내부에서 의미가 해결되지 않는 지시 표현.

예:

```text
"이것을 매일 먹었더니 놀라운 일이 벌어졌다"
"그가 마지막으로 한 말은 이것이었다"
```

주요 표현:

- 이것 / 이것들
- 그 / 그녀 / 그 사람
- 이 이유
- 이 방법
- 이 한 가지
- what happened next
- this / these / that
- he / she

단, 기사 앞 문맥이나 플랫폼 카드에서 지시 대상이 명확하게 제공되는 경우에는 자동으로 정보 공백으로 판정하지 않는다.

### B. 핵심 대상 생략

```text
"전문가들이 절대 하지 말라는 한 가지"
```

- 무엇을 하지 말라는지 제목에서 알 수 없음.

### C. 핵심 결과 생략

```text
"이 기능을 켰더니 믿기 힘든 결과가 나타났다"
```

- 핵심 결과가 제목에서 제시되지 않음. 작성자의 의도는 추정하지 않음.

### D. 과도한 모호성 / 저구체성

```text
"모두가 주목한 그의 선택"
```

기사의 핵심 사건을 특정하기 어려운 수준으로 추상화된 경우.

### E. Teasing

기사의 핵심 정보를 알려주기보다 궁금증 자체를 목표로 구성한 제목.

```text
"당신도 매일 하는 이 행동, 사실은…"
```

---

## 4.4 Information Gap이 아닌 경우

다음은 정보가 일부 생략되어도 원칙적으로 클릭베이트로 확정하지 않는다.

### 정상적인 요약 압축

제목은 본문 전체를 포함할 수 없으므로 모든 세부사항을 제공할 필요가 없다.

```text
"정부, 내년도 최저임금 결정"
```

세부 수치가 제목에 없더라도 핵심 사건 자체가 명확하면 정보 공백으로 보지 않는다.

### 일반적인 질문형 기사

```text
"환율은 왜 급등했나?"
```

- 대상: 환율
- 사건: 급등
- 질문: 원인

핵심 사건이 명확하므로 질문형이라는 이유만으로 IG로 판정하지 않는다.

---

# 5. 평가축 2 — Sensationalism / Exaggeration (SE)

## 5.1 정의

> **제목이 실제 기사 내용에 비해 사건의 중요성, 확실성, 감정적 강도 또는 결과의 규모를 필요 이상으로 확대하여 표현하는 정도.**

Biyani et al.(2016)은 클릭베이트의 주요 유형으로 **Exaggeration**을 명시했고 inflammatory, formatting, graphic 등의 유형도 구분했다. Scott(2021)은 superlatives와 intensifiers가 clickbait에서 통계적으로 과대표현됨을 보였다. 이후 연구에서도 감정적·과장적 표현은 clickbait annotation과 detection의 반복적 단서로 사용되고 있다.

## 5.2 핵심 판정 질문

> 제목의 표현 강도가 본문의 실제 정보 강도보다 유의미하게 큰가?

## 5.3 주요 indicator

### A. Hyperbole — 과장법

```text
본문: 새 업데이트에서 배터리 효율이 개선됐다.
제목: "스마트폰 역사를 완전히 뒤집을 혁명적 업데이트"
```

### B. Superlative — 최상급

- 최고의
- 최악의
- 역사상 가장
- 절대적인
- 전례 없는

단, 본문 근거가 실제로 해당 최상급을 지지하면 자동 클릭베이트가 아니다.

### C. Intensifier — 강화 표현

- 완전히
- 엄청난
- 충격적인
- 믿기 힘든
- 소름 돋는
- 놀라운

### D. Emotional / Inflammatory Framing

사실 전달보다 독자의 분노·공포·충격·놀람을 과도하게 자극하는 구성.

### E. Formatting Cue

- `!!!`
- 반복 물음표
- ALL CAPS
- 과도한 특수기호

이들은 **SE의 보조 indicator**이며 독립 평가축이 아니다.

---

## 5.4 과장과 단순 강조의 구분

다음 두 조건을 함께 본다.

1. **본문 근거가 표현 강도를 지지하는가?**
2. **해당 강조가 사건을 실질적으로 다른 규모·중요도로 인식하게 만드는가?**

예:

```text
"역대 최대 규모의 태풍 접근"
```

본문에 공신력 있는 자료와 동일한 기록 근거가 있다면 클릭베이트 과장으로 보지 않는다.

반면:

```text
본문: 일부 지역에서 강풍 가능성이 있음.
제목: "한반도를 초토화할 역대급 태풍"
```

본문이 해당 강도를 지지하지 않는다면 SE가 높다.

---

# 6. 평가축 3 — Headline–Content Incongruence (HCI)

## 6.1 정의

> **제목이 형성하는 핵심 주장·범위·확실성·대상·결론이 본문의 실제 내용과 일치하지 않는 정도.**

Biyani et al.(2016)의 taxonomy에는 `Bait-and-switch`, `Wrong`, `Exaggeration`과 같이 제목과 대상 페이지의 관계를 직접 다루는 유형이 포함된다. Jang et al.(2022)은 실제 한국 뉴스 데이터를 이용해 **headline–body incongruence**를 별도 탐지 문제로 다뤘으며, 제목과 본문뿐 아니라 부제·이미지 캡션 등의 보조 텍스트가 탐지에 유용함을 보였다. Scott(2023)은 고전적 hyperbolic clickbait와 달리 겉으로는 전통적 뉴스 제목처럼 보이지만 실제보다 높은 newsworthiness를 암시하는 **deceptive clickbait**를 분석했다.

## 6.2 핵심 판정 질문

> 제목을 읽은 독자가 형성하는 핵심 명제가 본문에서 실제로 지지되는가?

---

## 6.3 하위 오류 유형

### A. Unsupported Claim

제목의 핵심 주장이 본문에 근거가 없음.

```text
제목: "신기술이 치매를 치료했다"
본문: 초기 세포 실험에서 특정 반응이 관찰됐다.
```

### B. Scope Mismatch

본문보다 제목이 적용 범위를 넓힘.

예:

```text
본문: 특정 실험 조건에서 일부 참가자에게 효과
제목: "누구에게나 효과 있는 방법"
```

대표 패턴:

- 일부 → 전체
- 특정 집단 → 일반 인구
- 특정 조건 → 일반 상황
- 동물/세포 실험 → 인간 효과
- 한 제품 → 전체 제품군

### C. Certainty Mismatch

본문의 불확실성을 제목이 확정적으로 바꿈.

```text
본문: ~일 가능성이 있다.
제목: ~한다.
```

또는

```text
association → causation
가능성 → 확정
초기 결과 → 검증된 결론
```

### D. Entity Mismatch

본문보다 제목이 대상 집단을 잘못 일반화하거나 바꿈.

```text
본문: 일반의와 비교
제목: "AI가 의사를 능가했다"
```

### E. Outcome Mismatch

제목에서 제시한 결과와 본문의 실제 결과가 다름.

### F. Bait-and-Switch

제목에서 약속한 핵심 정보가 본문에 실질적으로 존재하지 않음.

### G. Direct Contradiction

제목의 핵심 명제가 본문과 직접 모순됨.

---

# 7. 세 평가축의 관계

```text
                        CLICKBAIT ANALYSIS
                               │
          ┌────────────────────┼────────────────────┐
          │                    │                    │
          ▼                    ▼                    ▼
 Information Gap       Sensationalism /       Headline–Content
      (IG)               Exaggeration (SE)      Incongruence (HCI)
          │                    │                    │
  핵심 정보 보류         강도·중요성 과장        주장·범위·결론 불일치
          │                    │                    │
 forward reference       hyperbole              unsupported claim
 ambiguity               superlative            scope mismatch
 teasing                 intensifier            certainty mismatch
 low concreteness        emotional framing      entity mismatch
 omission                formatting cue         bait-and-switch
```

### 중요

세 축은 원인–결과 관계가 아니라 **서로 다른 관찰 차원**이다.

예를 들어 다음 제목은:

```text
"이것 하나면 암이 완전히 사라진다"
```

- IG: `이것`의 정체를 숨김
- SE: `완전히 사라진다`는 강한 표현
- HCI: 본문이 세포 실험 수준이라면 치료 효과를 지지하지 않음

따라서 세 축 모두 동시에 높을 수 있다.

---

# 8. 프로젝트 라벨 스키마

## 8.1 권장 저장 형식

최종 `clickbait` 0/1만 저장하지 말고 **축별 라벨을 함께 보존**한다.

```json
{
  "guideline_version": "2.0",
  "article_version": null,
  "assessment_status": "insufficient_information",
  "information_gap": null,
  "sensationalism_exaggeration": null,
  "headline_content_incongruence": null,
  "clickbait_label": "undetermined",
  "assessment_issues": ["NOT_ASSESSED"],
  "reason_codes": [],
  "evidence": [],
  "publication_status": "held"
}
```

위 JSON은 미평가 상태의 저장 틀. 실제 판정·공개 전에는 기사 버전과 근거 등 필수 항목을 채운다. `publication_status`는 판정 라벨과 별도로 관리하며, 라벨만으로 공개 상태를 변경하지 않는다.

권장 이유:

- 같은 clickbait라도 발생 원인을 구분 가능
- 모델 오류 분석 가능
- 설명 가능한 판정 제공 가능
- 이후 기준 변경 시 재라벨링 비용 감소

---

## 8.2 축별 판정 수준

본 프로젝트에서는 각 축을 아래와 같이 `0 / 1 / 2`로 기록하는 것을 권장한다.

> **주의:** 이 0/1/2 척도와 최종 결합 규칙은 문헌에 존재하는 보편적 표준 점수가 아니라 프로젝트 운영을 위한 조작적 척도이다. 실제 데이터에서 평가자 합의도와 성능을 검증한 뒤 수정해야 한다.

### 0 — 없음

축에 해당하는 실질적인 문제가 없음.

### 1 — 경계

판정에 필요한 입력은 확보했으나 정상적 압축·강조와 실질적 문제를 구분하기 어려움. 단순 단서만 있고 실질적 문제가 없다고 확인한 경우는 0. 입력 부족은 1이 아니라 판단 불가로 기록.

### 2 — 명확함

독자의 기대나 정보 획득을 실질적으로 변화시킬 정도의 정보 공백·과장·불일치가 근거와 함께 확인됨.

이 척도는 축의 해당 여부와 판정 수준을 기록한다. 피해 심각도·모델 확신도·투자 위험 점수가 아니며, 2점도 자동 표시 승인을 뜻하지 않는다.

## 8.3 판단 가능 여부

- 각 축의 판단 불가 점수는 `null`. 미평가 항목의 기본값으로 0을 채우지 않는다.
- `assessment_status`: 세 축 모두 판정 가능하면 `assessable`, 하나라도 판단 불가이면 `insufficient_information`.
- `assessment_issues`: 판단 불가인 축과 사유를 기록. 본문 누락·불완전, 버전 불일치, 필요한 표시 문맥 미확보 등.
- 원문과 비교 근거가 충분하나 해석이 경계이면 해당 축 1. 비교할 자료 자체가 부족하면 `null`.
- 일부 축이 2여도 미평가 축이 있으면 개별 판단은 보존하되 전체 라벨은 `undetermined`. 공개 분석은 보류.
- `guideline_version`과 `article_version`을 필수 기록. 사람이 수정한 판정은 수정자·사유·시각과 함께 이력 보존.

---

# 9. 최종 Clickbait 판정 규칙

## 9.1 공통 초기 결합 규칙

아래 순서로 적용한다. 이 규칙의 데이터 적합성·평가자 일치도는 미검증이며, 사용자 승인을 받아 초기 기준으로 채택한다.

| 순서 | 조건 | 내부 라벨 |
|---|---|---|
| 1 | 하나 이상의 축이 판단 불가(`null`) | `undetermined`: 판단 불가 |
| 2 | 세 축 모두 판정 가능하고 하나 이상이 2 | `clickbait`: 클릭베이트 후보 |
| 3 | 세 축 모두 판정 가능하고 2는 없으며 하나 이상이 1 | `borderline`: 경계 |
| 4 | 세 축 모두 0 | `non_clickbait`: 현재 기준의 신호 없음 |

- 단일 축에만 실질적 불확실성이 있어도 경계로 보존. 경계 축의 개수만으로 비클릭베이트 처리하지 않는다.
- 표현 단서가 있어도 실질적 문제가 없다고 확인되면 해당 축 0. 판단 불가를 0으로 대체하지 않는다.
- `non_clickbait`는 사실성·투자 안전성 인증이 아니다.
- 최종 라벨과 별개로 축별 점수·이유 코드·근거·판단 불가 사유를 유지한다.

## 9.2 사용자 공개와의 연결

**축별 판정 → 근거 확인 → 공개 조건 검사 → 표시·사람 검토·보류**

| 내부 라벨·상태 | 서비스 처리 원칙 |
|---|---|
| `clickbait` | 후보 판정. 근거·공개 조건·현재 운영 단계의 승인 충족 후에만 의심 신호 제공 |
| `borderline` | 자동 공개 보류 후 사람 검토. 경계라는 이유만으로 ‘조건 확인 필요’로 자동 치환하지 않음 |
| `non_clickbait` | 근거·공개 조건 충족 시 ‘신호 미검출’로 안내 가능. 정상·안전 인증 금지 |
| `undetermined` 또는 공개 근거 미확보 | 분석 결과 미공개. 보류 이유·이용 가능한 원문 경로는 안내 가능 |

- ‘조건 확인 필요’는 별도 표시 정책. 사람이 검토해 클릭베이트 의심 근거는 부족하지만 안내할 조건이 확인된 경우 등에 적용하며, 해당 조건의 근거와 승인 필요.
- 서비스 지원 범위 안의 해석 경계는 사람이 검토. 입력 부족은 재확보 전, 지원 범위 밖은 범위 변경 승인 전 공개 불가.
- 사람 검토 뒤에도 경계가 해소되지 않으면 의심 신호는 보류. 근거가 확인된 조건 안내를 제공할 경우 신호·이유·근거·조건을 일관된 묶음으로 다시 승인.
- 현재 기획의 초기 사용자 공개는 전건 사전 승인. 운영 자동 표시는 별도 평가·팀장 승인 후 허용된 범위에서만 가능.
- 판정 수준 0/1/2, 자동 표시 허용 기준, 사람 검토 전환 조건을 구분. 자동 표시 임계값·합격 수치는 별도 평가 전에 확정.

## 9.3 이진 라벨이 필요한 경우

- `borderline`과 `undetermined`를 별도로 보존. 임의로 `clickbait` 또는 `non_clickbait`에 합치지 않는다.
- 이진 학습용 변환은 목적·포함/제외 기준·제외 건수와 원본 라벨을 기록. 판단 불가는 입력 보완·재판정 전 정답 라벨로 사용하지 않는다.
- 대회 제공 라벨을 본 기준과 동일하다고 가정하지 않는다. 원래 라벨과 프로젝트 판정을 함께 저장하고 대응 관계·불일치를 검토한다.
- 변환 규칙은 개발 자료로 정하고 별도 평가 전에 고정한다.

---

# 10. 입력 정보에 따른 판정 가능 범위

## 10.1 제목만 있는 경우

판정 가능:

- Information Gap의 언어적 단서
- Sensationalism의 언어적 단서

판정 제한:

- 실제 과장 여부
- Headline–Content Incongruence
- 범위/확실성 왜곡

따라서 제목-only 모델은 엄밀히는 다음을 탐지한다.

> **clickbait-style / clickbait cue likelihood**

본문과 비교하지 않고 HCI를 추론해서는 안 된다. 제목만으로 수집한 단서는 별도 보존하되, 본 서비스의 완전한 3축 판정은 수행하지 않는다. 미판정 축은 `null`, 전체 라벨은 `undetermined`로 기록하고 공개 분석은 보류한다.

---

## 10.2 제목 + 리드/요약문

가능 범위가 확대된다.

- IG
- SE의 상대적 강도 비교
- 제한적 HCI

단, 기사 핵심 근거가 리드에 포함되지 않을 수 있다. 탐색용 부분 비교와 전체 기사 판정을 구분한다. 현재 서비스의 전체 본문 입력 요건을 충족하지 못하면 전체 라벨은 `undetermined`, 공개 분석은 보류한다.

---

## 10.3 제목 + 전체 본문

프로젝트의 **권장 기준 입력**이다.

- IG
- SE
- HCI

세 축을 비교할 권장 입력 조건이다. 전체 본문 확보만으로 정확성을 보장하지 않는다. 입력 완전성·기사 버전·비교 근거를 확인한 뒤 축별 판정 가능 여부를 정한다.

---

# 11. Reason Code 표준

모델/라벨러가 자유서술만 하지 않도록 아래 reason code를 사용한다.

## Information Gap

```text
IG_FORWARD_REFERENCE
IG_ENTITY_OMISSION
IG_OUTCOME_OMISSION
IG_CAUSE_OMISSION
IG_AMBIGUITY
IG_LOW_CONCRETENESS
IG_TEASING
```

## Sensationalism / Exaggeration

```text
SE_HYPERBOLE
SE_SUPERLATIVE
SE_INTENSIFIER
SE_EMOTIONAL_FRAMING
SE_INFLAMMATORY
SE_FORMATTING
SE_GRAPHIC_FRAMING
```

## Headline–Content Incongruence

```text
HCI_UNSUPPORTED_CLAIM
HCI_SCOPE_MISMATCH
HCI_CERTAINTY_MISMATCH
HCI_ENTITY_MISMATCH
HCI_OUTCOME_MISMATCH
HCI_BAIT_AND_SWITCH
HCI_DIRECT_CONTRADICTION
```

---

# 12. Evidence 기록 규칙

**사용자에게 공개할 모든 분석 결과에는 검증 가능한 근거가 필수.** 내부 후보 기록과 공개 가능한 결과를 구분한다.

- 공통: 제목 표현·주장, 실제 본문 인용과 문장 위치, 연결 이유, 기사 버전·기준 버전 기록. 인용문과 해석·요약을 구분.
- IG: 누락된 핵심 정보, 본문의 대응 내용, 정상적인 압축과 다른 이유 기록. 표시 카드·부제 문맥을 사용했다면 함께 보존.
- SE: 과장으로 판단한 표현과 본문의 규모·강도·확실성 대조 근거 기록.
- HCI: 주장·범위·대상·확실성·결론 중 불일치 항목과 대응 근거 기록.
- 본문에서 근거를 찾지 못했다는 판정: 전체 본문 확보 여부와 검토 범위 기록. 일부 검색 결과의 부재만으로 본문 전체에 근거가 없다고 단정하지 않음.
- 신호 미검출: 비교한 핵심 주장·본문 근거와 적용 기준을 기록. 조건 안내에도 안내할 조건의 근거 필요.
- 근거·위치·버전 확인 실패 시 해당 분석 결과는 미공개. 보류 사유와 원문 경로 안내는 가능.

아래는 기존 설명용 HCI 예시이며 실제 기사·측정 결과 또는 완전한 공개 레코드가 아니다. 실제 공개에는 위 필수 항목을 추가한다.

예:

```json
{
  "headline": "AI가 의사를 뛰어넘었다",
  "headline_content_incongruence": 2,
  "reason_codes": ["HCI_ENTITY_MISMATCH", "HCI_SCOPE_MISMATCH"],
  "evidence": [
    {
      "headline_claim": "AI > 의사",
      "article_evidence": "특정 피부암 데이터셋에서 일반의보다 높은 성능, 피부과 전문의와 유의한 차이 없음"
    }
  ]
}
```

### Evidence 원칙

- 제목의 어떤 표현이 문제인지 명시한다.
- 본문의 어느 내용과 비교했는지 명시한다.
- “느낌상 과장” 같은 근거 없는 설명을 금지한다.
- 외부 사실검증을 수행하지 않았다면 외부 진실성에 대해 단정하지 않는다.

---

# 13. 판정 절차

## Step 0. 입력·판정 가능 여부 확인

- 제목·전체 본문·버전·필요한 표시 문맥 확인.
- 미확보 항목은 사유 기록, 미판정 축은 `null`로 유지. 입력 부족을 경계 또는 문제없음으로 처리하지 않음.

## Step 1. 제목의 핵심 명제 추출

다음을 구조화한다.

```text
주체(Entity)
행위/사건(Action/Event)
대상(Object)
결과(Outcome)
범위(Scope)
확실성(Certainty)
핵심 평가/강도(Intensity)
```

---

## Step 2. Information Gap 평가

확인:

- 해결되지 않는 지시어가 있는가?
- 기사 핵심 대상이나 결과가 불필요하게 숨겨졌는가?
- 제목이 지나치게 모호해 클릭해야만 기본 의미가 완성되는가?

---

## Step 3. Sensationalism / Exaggeration 평가

확인:

- 과장어·최상급·강화어가 있는가?
- 해당 표현 강도를 본문이 지지하는가?
- 제목이 사건의 중요도나 정서적 강도를 실질적으로 부풀리는가?

---

## Step 4. 본문 핵심 주장 추출

제목의 구조와 동일하게 본문의 핵심 정보를 추출한다.

---

## Step 5. Headline–Content Incongruence 평가

비교:

```text
Entity ↔ Entity
Action/Event ↔ Action/Event
Outcome ↔ Outcome
Scope ↔ Scope
Certainty ↔ Certainty
```

---

## Step 6. Reason Code와 근거 저장

판정 결과만 저장하지 말고 원인과 evidence를 남긴다. 9절의 우선순위로 최종 라벨을 결정한다.

## Step 7. 공개 조건 별도 검사

12절의 필수 근거, 지원 범위, 운영 단계의 승인 조건을 검사한다. 후보 라벨만으로 공개하지 않는다. 검토자가 판정을 수정하면 축별 점수·라벨·근거를 함께 갱신하고 변경 이력을 기록한다.

---

# 14. 대표 판정 예시

기존 기준 설명용 예시이며 실제 기사나 검증 결과가 아니다. 본문 요약은 판정 원리를 설명하기 위한 것으로, 실제 라벨링·공개에는 전체 본문·버전·근거를 확보한다.

## 사례 A — 제목에서 정보 공백 단서가 있으나 본문 미확보

### 제목

```text
"그가 마지막으로 선택한 이것, 모두가 놀랐다"
```

### 판정

```text
IG = null
SE = null
HCI = null
단서: IG 지시 대상·결과 생략, SE 강화 표현
최종 라벨: undetermined
공개 상태: 분석 보류. 전체 본문·표시 문맥 확보 후 재판정
```

### 이유

- `그`의 대상이 불분명
- `이것`의 내용이 불분명
- 핵심 결과를 클릭 이후로 유예

---

## 사례 B — 질문형이지만 비클릭베이트

### 제목

```text
"한국은행은 왜 기준금리를 동결했나?"
```

### 본문

금리 동결의 배경과 주요 근거를 설명.

### 판정

```text
IG = 0
SE = 0
HCI = 0
NON_CLICKBAIT
```

질문형이라는 이유만으로 clickbait가 아니다.

---

## 사례 C — 과장

### 제목

```text
"스마트폰 역사를 완전히 뒤집은 충격적인 배터리 기술"
```

### 본문

기존 대비 일부 효율 개선을 보고.

### 판정

```text
IG = 0
SE = 2
HCI = 1 (제시된 요약만으로 세부 불일치 해석은 경계)
CLICKBAIT
```

`완전히 뒤집은`, `충격적인` 표현이 본문의 개선 규모보다 강하다.

---

## 사례 D — 범위와 대상 불일치

### 제목

```text
"AI가 의사보다 암을 더 정확히 진단했다"
```

### 본문

특정 피부암 데이터셋에서 일반의보다 높은 성능. 전문의와는 유의한 차이 없음.

### 판정

```text
IG = 0
SE = 1
HCI = 2
```

Reason:

```text
HCI_ENTITY_MISMATCH
HCI_SCOPE_MISMATCH
```

---

## 사례 E — 강한 표현이지만 근거가 있는 경우

### 제목

```text
"관측 이래 가장 높은 9월 기온 기록"
```

### 본문

공식 기상 관측 자료에서 해당 기록이 확인됨.

### 판정

```text
IG = 0
SE = 0
HCI = 0
```

최상급 표현 자체는 클릭베이트가 아니다. 본문 근거가 그대로 지지한다.

---

# 15. 판정 시 금지사항

## 15.1 특정 단어 기반 자동 확정 금지

```text
"충격" 포함 → clickbait
"왜" 포함 → clickbait
"이것" 포함 → clickbait
```

같은 규칙은 사용하지 않는다.

---

## 15.2 제목 길이로 판정 금지

clickbait corpus에서 평균 길이 차이가 관찰된 연구가 있지만 제목 길이는 매체·언어·도메인에 크게 의존하는 보조 feature다.

---

## 15.3 출처 자체로 판정 금지

```text
A언론사 → clickbait
B언론사 → non-clickbait
```

같은 source shortcut을 사용하지 않는다.

모델 학습에서도 출처 정보가 label leakage를 일으킬 수 있으므로 별도 검증한다.

---

## 15.4 외부 사실을 임의로 추측하지 않는다

본문과 제목이 모두 같은 주장을 할 경우, 별도의 외부 근거 없이는 그 주장이 거짓이라고 판정하지 않는다.

---

## 15.5 클릭 수가 높다는 이유로 clickbait라 판정하지 않는다

높은 CTR은 clickbait의 정의가 아니다.

Aubin Le Quéré & Matias(2025)는 headline concreteness와 CTR의 관계가 단순 단조 관계가 아니라 조건에 따라 달라지는 비선형 관계임을 보였다. 따라서 **많이 클릭됨 = clickbait**는 성립하지 않는다.

---

# 16. 기존 taxonomy와 프로젝트 3축의 대응

Biyani et al.(2016)의 8개 유형을 프로젝트 기준에 대응시키면 다음과 같다.

| Biyani taxonomy | 프로젝트 처리 |
|---|---|
| Exaggeration | SE |
| Teasing | IG |
| Inflammatory | SE indicator |
| Formatting | SE surface cue |
| Graphic | SE / content-specific cue |
| Bait-and-switch | HCI |
| Ambiguous | IG |
| Wrong | HCI에 포함 가능. 단 외부 factuality와 구분 |

이처럼 기존 taxonomy를 그대로 점수축으로 사용하지 않는 이유는 **서로 다른 추상화 수준의 현상이 섞여 있기 때문**이다.

예:

- Formatting = 표면 형식
- Ambiguous = 정보 전달 방식
- Bait-and-switch = 제목–본문 관계
- Wrong = 사실성

프로젝트 3축은 이들을 상위 개념으로 재정리한다.

---

# 17. 근거 수준

## 강한 근거

### Information Gap / Forward Reference

- 대규모 headline corpus 분석
- 통계적 corpus 비교
- 실제 headline A/B experiment의 대규모 meta-analysis

따라서 프로젝트 핵심축으로 채택한다.

### Exaggeration / Sensational Linguistic Cues

- 초기 clickbait taxonomy에서 반복적으로 정의
- corpus 기반 통계적 차이 확인
- 다수 detection 연구에서 활용

따라서 핵심축으로 채택한다.

### Headline–Content Relationship / Incongruence

- 초기 taxonomy의 bait-and-switch, wrong, exaggeration과 연결
- 별도 incongruent-headline detection 연구 존재
- deceptive clickbait 연구에서 headline이 실제 newsworthiness보다 강한 기대를 만드는 현상 분석

따라서 제목만 보는 스타일 탐지를 넘어 실제 콘텐츠 충실도를 평가하기 위한 핵심축으로 채택한다.

---

# 18. 모델 설계 권고

## 18.1 단일 binary classifier보다 다축 예측 권장

권장 구조:

```text
Headline + Article
        │
        ▼
 ┌───────────────┐
 │ Feature/LLM   │
 │   Analyzer    │
 └───────┬───────┘
         │
 ┌───────┼────────┐
 ▼       ▼        ▼
 IG      SE       HCI
 │       │        │
 └───────┼────────┘
         ▼
 Final clickbait label
 + reason codes
 + evidence
```

장점:

- 오류 원인 분석 가능
- 설명 가능성 향상
- 새로운 clickbait 스타일에 대한 대응력 증가
- threshold 조정 용이

---

위 구조는 분석 결과까지의 흐름이다. 입력·축별 판단 가능 여부를 먼저 확인하고, 분석 후 별도 공개 정책으로 표시·사람 검토·보류를 결정한다.

## 18.2 Title-only 모델과 Title–Body 모델을 구분

### Title-only

목표:

```text
clickbait-style detection
```

주요 대상:

- IG cue
- SE cue

### Title–Body

목표:

```text
clickbait + headline faithfulness analysis
```

주요 대상:

- IG
- SE
- HCI

두 모델의 성능을 같은 의미로 비교하지 않는다.

---

# 19. Annotation 검증 절차

본 기준은 문헌 기반이지만 실제 프로젝트 데이터에 적용하기 전 **평가자 일치도 검증**이 필요하다.

권장 절차:

1. 전체 데이터와 별도로 pilot sample 구성
2. 최소 2명 이상의 독립 평가자가 동일 샘플 라벨링
3. 각 축별 disagreement 분석
4. 모호한 규칙 수정
5. 변경 영향에 따라 annotation guideline 버전 업데이트
6. 본 라벨링 진행
7. 축별 판정·최종 라벨·근거 품질·판단 불가 사유를 별도로 검증
8. 기준·모델·프롬프트·합격 기준을 고정한 뒤 분리된 자료로 평가

- 초기 독립 라벨링은 서로의 판정과 AI 출력을 보지 않고 수행. 불일치 조정 전·후 기록을 구분.
- 단일 축 경계, 판단 불가, 인용·버전 오류, 근거 없는 공개 차단을 검증 항목에 포함.
- 축별 오탐·미탐과 설명 오류, 보류율·판정 가능 비율을 함께 보고. 판단 불가 제외로 성능이 좋아 보이지 않도록 제외 사유·건수 공개.
- 기준 설정에 사용한 기사·유사 기사가 별도 평가에 섞이지 않도록 점검.
- 본 절은 검증 계획. 평가자 일치도·성능·합격 수치는 아직 확보·확정되지 않음.

권장 측정:

- Cohen's κ: 2명 평가자
- Fleiss' κ: 3명 이상 평가자
- Krippendorff's α: 결측/다중 척도 포함 시 유용

중요한 것은 특정 합의도 수치를 기계적으로 목표로 삼는 것이 아니라 **어떤 축에서 불일치가 발생하는지 분석하는 것**이다.

특히 다음 구분에서 disagreement가 발생할 가능성이 높다.

- 정상적인 요약 생략 vs 정보 공백
- 강조 vs 과장
- 합리적 일반화 vs scope mismatch
- 제목의 함축 vs unsupported claim

---

# 20. 프로젝트 공식 요약

## Clickbait의 세 핵심축

```text
1. Information Gap
   → 클릭하지 않으면 핵심 정보가 불필요하게 해결되지 않는가?

2. Sensationalism / Exaggeration
   → 실제 내용보다 중요성·감정적 강도·결과를 과도하게 부풀리는가?

3. Headline–Content Incongruence
   → 제목의 핵심 주장·범위·확실성·대상·결론이 본문과 불일치하는가?
```

## 독립축으로 두지 않는 요소

```text
Forward reference → IG의 indicator
Ambiguity         → IG의 indicator
Teasing           → IG의 strategy
Question form      → 단순 cue
Superlative        → SE의 indicator
Emotional words    → SE의 indicator
!!! / ALL CAPS     → SE의 surface cue
Scope expansion    → HCI subtype
Certainty shift    → HCI subtype
Bait-and-switch    → HCI subtype
Falsehood          → HCI와 겹칠 수 있으나 외부 factuality와 별도 관리
```

## 최종 원칙

> **클릭베이트는 특정 단어나 문체 하나로 정의하지 않는다. 정보 제공 방식, 표현 강도, 제목과 실제 내용의 관계를 분리하여 평가한다.**

---

# 21. 주요 연구 근거

## [R1] Blom & Hansen (2015)

Blom, J. N., & Reinecke Hansen, K. (2015). *Click bait: Forward-reference as lure in online news headlines*. Journal of Pragmatics, 76, 87–100.

- 100,000개 온라인 뉴스 제목 분석
- forward-reference를 온라인 뉴스에서 클릭을 유도하는 반복적 장치로 분석
- discourse deixis와 cataphora를 주요 형태로 구분

DOI: https://doi.org/10.1016/j.pragma.2014.11.010

---

## [R2] Biyani, Tsioutsiouliklis & Blackmer (2016)

Biyani, P., Tsioutsiouliklis, K., & Blackmer, J. (2016). *“8 Amazing Secrets for Getting More Clicks”: Detecting Clickbaits in News Streams Using Article Informality*. Proceedings of the AAAI Conference on Artificial Intelligence, 30(1).

- 대표적 초기 clickbait taxonomy 제안
- Exaggeration, Teasing, Inflammatory, Formatting, Graphic, Bait-and-switch, Ambiguous, Wrong의 8개 유형 사용
- 기사 informality 등 다양한 특징을 이용한 탐지 실험 수행

DOI: https://doi.org/10.1609/aaai.v30i1.9966

---

## [R3] Scott (2021)

Scott, K. (2021). *You won't believe what's in this paper! Clickbait, relevance and the curiosity gap*. Journal of Pragmatics.

- clickbait와 일반 제목의 corpus 비교
- definite referring expressions 및 superlatives/intensifiers가 clickbait에서 통계적으로 과대표현됨을 분석
- 이 언어적 요소가 information gap을 형성하는 방식을 설명

Source: https://www.sciencedirect.com/science/article/pii/S0378216621000229

---

## [R4] Jang et al. (2022)

Jang, J., Cho, Y. S., Kim, M., & Kim, M. (2022). *Detecting incongruent news headlines with auxiliary textual information*. Expert Systems with Applications, 199, 116866.

- 한국 실제 뉴스 기반 incongruent headline dataset 연구
- 제목–본문의 lexical/contextual relationship을 탐지
- subtitle, image caption 등 보조 텍스트 활용 효과 분석

DOI: https://doi.org/10.1016/j.eswa.2022.116866

---

## [R5] Scott (2023)

Scott, K. (2023). *“Deceptive” clickbait headlines: Relevance, intentions, and lies*. Journal of Pragmatics, 218, 71–82.

- 전통적 hyperbolic clickbait와 다른 deceptive clickbait 분석
- 겉으로는 일반 뉴스 제목과 유사하지만 실제보다 높은 newsworthiness를 암시하는 현상을 분석
- misleading과 lying의 관계를 relevance-theoretic 관점에서 논의

Source: https://www.sciencedirect.com/science/article/pii/S0378216623002643

---

## [R6] Jácobo-Morales & Marino-Jiménez (2024)

Jácobo-Morales, D., & Marino-Jiménez, M. (2024). *Clickbait: Research, challenges and opportunities – A systematic literature review*. Online Journal of Communication and Media Technologies, 14(4), e202458.

- 2015–2023년 Scopus/Web of Science 기반 clickbait 연구 동향 검토
- 주요 연구 흐름을 detection algorithms, semantic techniques, curiosity arousal, headline credibility 등으로 정리

DOI: https://doi.org/10.30935/ojcmt/15267

---

## [R7] Aubin Le Quéré & Matias (2025)

Aubin Le Quéré, M., & Matias, J. N. (2025). *When curiosity gaps backfire: effects of headline concreteness on information selection decisions*. Scientific Reports, 15, 994.

- Registered Report
- 8,977개의 실제 headline A/B experiment meta-analysis
- headline concreteness와 CTR의 관계가 조건에 따라 비선형적임을 확인
- 단순히 더 모호할수록 더 많이 클릭된다는 가설을 지지하지 않음

DOI: https://doi.org/10.1038/s41598-024-81575-9

---

## [R8] Nguyen et al. (2025)

Nguyen, D. P., Tran, T. K., Nguyen, Y. M., & Vo, B. (2025). *ViClickbait-2025: A comprehensive dataset for Vietnamese clickbait detection*. Data in Brief, 63, 112164.

- 2023–2025년 8개 베트남 뉴스 플랫폼에서 3,414개 headline 구축
- 3인 독립 annotation 및 불일치 조정 절차 사용
- Cohen's κ = 0.822 보고
- 최근 언어권별 clickbait 데이터 구축 및 annotation 흐름의 사례

DOI: https://doi.org/10.1016/j.dib.2025.112164

---

# 22. 변경 관리

본 문서는 모델 성능이나 개인적 판단만으로 수정하지 않는다.

기준 변경이 필요한 경우 다음을 기록한다.

```text
변경 이유
영향 받는 평가축
기존 규칙
수정 규칙
근거 논문 또는 데이터 분석
재라벨링 필요 여부
버전 번호
```

권장 버전 정책:

```text
v1.x : 표현·예시·세부 기준 수정
v2.x : 핵심 평가축 또는 최종 판정 구조 변경
```

---

## 22.1 v2.0 변경 기록 · 2026-10-01

- **승인 근거:** 팀장이 공통 초기 기준 채택, 판단 불가 분리, 단일 축 경계 보존, 공개 근거 필수를 승인.
- **변경 이유:** 입력 부족을 문제없음으로 취급하거나 경계·근거 없는 판정을 공개하는 경로 방지.
- **영향 축:** IG·SE·HCI 모두. 핵심 3축은 유지.
- **기존 규칙:** 0/1/2와 3종 라벨, 둘 이상 1일 때 경계, HCI 근거는 가능한 경우 기록.
- **수정 규칙:** 판단 불가 `null`·`undetermined` 추가, 2가 없고 하나 이상 1이면 경계, 공개 근거 필수·라벨과 공개 승인 분리.
- **설명 정비:** 의도 추정 표현 제거, 중복 가능한 평가 차원 명시, 판정 수준과 피해 심각도 분리.
- **검증 상태:** 사용자 승인에 따른 운영 기준 보완. 변경 규칙의 평가자 일치도·성능 개선은 미검증. 19절에 따라 확인.
- **기존 라벨 영향:** v1.0 라벨을 자동 덮어쓰지 않음. 단일 축 1, 입력 부족, 근거 미기록 사례 재검토. 규칙·입력 적합성 확인 후 변환 여부와 변경 이력 기록. 수행 여부는 미확인.
- **버전 근거:** 최종 판정 구조 변경이므로 본 문서의 버전 정책에 따라 v2.0 적용.

---

# Appendix A. 최소 판정 체크리스트

```text
[입력과 공개 조건]
□ 제목·전체 본문·버전·필요한 표시 문맥을 확보했는가?
□ 판단 불가를 null로 기록하고 0 또는 경계로 대체하지 않았는가?
□ 단일 축의 실질적 경계도 보존했는가?
□ 공개할 결과의 인용·위치·연결 이유·버전이 확인되는가?
□ 후보 판정과 운영 단계별 공개 승인을 분리했는가?

[Information Gap]
□ 제목만으로 핵심 사건/대상/결과를 이해할 수 있는가?
□ unresolved reference가 있는가?
□ 핵심 정보를 클릭 이후로 불필요하게 유예하는가?

[Sensationalism / Exaggeration]
□ 제목에 과장·최상급·강화 표현이 있는가?
□ 본문이 해당 표현 강도를 지지하는가?
□ 제목이 사건의 중요도나 정서적 강도를 부풀리는가?

[Headline–Content Incongruence]
□ 제목의 핵심 주장이 본문에서 지지되는가?
□ 범위가 확대되었는가?
□ 가능성이 확정으로 바뀌었는가?
□ 비교 대상이나 주체가 일반화되었는가?
□ 제목에서 약속한 핵심 내용이 실제 본문에 존재하는가?
```

---

# Appendix B. 한 줄 판정 규칙

> **제목이 독자가 알아야 할 핵심 정보를 불필요하게 비워 두거나(IG), 실제 내용보다 과장·선정적으로 표현하거나(SE), 본문이 지지하지 않는 핵심 기대를 형성하면(HCI) 클릭베이트 가능성이 있다. 단, 단순한 문체적 cue만으로는 확정하지 않는다.**
