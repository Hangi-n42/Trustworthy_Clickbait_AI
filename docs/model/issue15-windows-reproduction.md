# #15 Windows A.X 재현 · 2026-11-11

PR #25 `5a83d82` 위에서 허용 합성 입력 QA-NORMAL-01의 A 경로를 재현했다. 실제 기사 성능 평가나 독립 평가 결과가 아니다. 원문·원응답·후보·검사 기록은 접근 제한 증빙 묶음으로 전달한다.

## 원인과 수정

- Windows에서 XGrammar의 CUDA 마스킹이 Triton을 요구하여 추론이 실패했다. Windows는 로짓 문법 마스킹만 CPU에서 처리하고 원래 장치·dtype으로 돌려준다. 모델 본체는 CUDA, lm_head는 기존 CPU 배치를 유지한다.
- 기존 A 실패 기록에는 원문에 없는 중복 단어 인용이 있었다. 인용의 문단 ID와 해당 원문 문단 전체를 JSON schema의 같은 분기에 묶었다. 생성 이후 원응답을 고치는 방식이 아니다. 기존 인용 검증도 유지한다.
- 첫 수정본의 문맥 감사가 `conditions=match, locations=[]`를 반환해 검증에 실패했다. match/mismatch는 실제 원문 위치를 하나 이상 요구하고 unknown은 빈 위치를 허용하도록 문법을 제한했다. 검사기는 `ax-context-v15`로 변경했다. 의미적 정합성을 문법만으로 보증하지 않는다.

## 실제 실행

실행 코드 `fd89b5a1a29e6ff7df4e6c7ac8c234e6f74ffe92`, 공식 모델 리비전 `ba21c20ea1b31ded1ec3e2fb432335077dc4be98`.

| 항목 | 결과 |
| --- | --- |
| 환경 | RTX 4060 Ti 8GB, Python 3.11.9, torch 2.7.1+cu128, transformers 4.57.6, xgrammar 0.2.9 |
| 양자화 | 4bit NF4, double quant, FP16 compute, cpu_head |
| 분석 ID / 버전 | `20179e44-1a43-452b-9906-68f7f8e4b886` / `1` |
| 후보 전체 canonical SHA-256 | `9ca24c87f9dcc9ee0ff19bfc31a58bea286f9000e6af9b3a03d3da8683d55c46` |
| 문맥 검사 ID | `4194daf4-de18-4e15-adc7-49b5491df088` |
| 생성 | 완료, 입력 959 / 출력 177 토큰, 생성 22.06초, 프로세스 34.21초 |
| torch peak allocated | 4,956,703,744 bytes; 전체 GPU 사용량은 아님 |
| 규칙 / 문맥 검사 | 모두 통과, 문맥 검사 프로세스 50.38초 |
| 승인 없는 제공 | 종료 2, held, missing_review, bundle 없음 |
| 틀린 인용 대조 | 규칙 검사 citation_not_at_location; 제공 held, bundle 없음 |
| 승인 후 제공 | 실제 팀장 판단 대기, 미실행 |

틀린 인용 대조는 새 후보의 복사본을 의도적으로 변경한 시험이다. 모델의 자연 출력이나 유효한 수정본이 아니다. 규칙 검사는 인용 오류를 별도로 검출했고, 제공 단계에서는 출처·검사 버전 불일치와 승인 부재도 함께 차단했다.

## 재현 및 검토

접근 제한 묶음의 `README.md`, `inputs/QA-NORMAL-01.json`, `final-config.json`, `final/`, `final-held/`, `bad-quote/`를 사용한다. 설치·키·검토 명령은 [실행 안내](README.md)를 따른다. 새 실행은 새 경로와 새 승인으로 진행한다. 후보 전체 해시는 `clue.records.digest(candidate)`이며 파일 바이트 해시나 `_provenance.candidate_hash`와 구분한다.

테스트 112개 통과. 실제 XGrammar로 원문 변형·문단 불일치 거부와 근거 위치 필수화를 확인했고, CPU/CUDA 로짓 마스킹의 장치·상태 보존을 확인했다. 첫 수정 커밋은 별도 에이전트 코드 리뷰에서 차단 문제 없음으로 확인했다.

남은 한계: CPU 왕복 비용, 긴 문단 전체 인용의 토큰 예산 증가, 간결한 핵심 문장을 요구하는 기존 프롬프트와 전체 문단 문법의 표현 차이가 있다. 이번 짧은 합성 입력 성공을 긴 기사 성능으로 일반화하지 않는다. 새로운 후보에 대한 실제 팀장 승인 후 동일 해시·버전으로 provided와 bundle 및 로그를 확인해야 #15 A가 완료된다. 이전 C v3 승인은 재사용하지 않는다.
