# C v3 서명 키 분실 시 재실행 인계

2026-11-12 민건의 [보류 확인](https://github.com/Hangi-n42/Trustworthy_Clickbait_AI/issues/15#issuecomment-6806109589)에 대한 기술 절차다. 실제 재실행·팀장 승인·제공 완료 기록이 아니다.

## 현재 상태

기존 C v3 후보와 팀장 승인 대상의 해시는 같지만, 당시 호스트 키와 연결된 출처·검사·승인 기록을 검증할 수 없어 `unverified_provenance`, `context_check_invalid`, `missing_review`로 보류됐다. 사람의 기존 승인 의사가 없었다는 뜻과 구분한다. 기존 후보·승인·실패 로그는 그대로 보존한다. 키를 새로 만들어 옛 기록에 재서명하는 방법은 사용하지 않는다.

## 진행 순서

1. 실행 담당자가 기존 실행 환경의 비공개 키 저장 위치·백업을 확인한다. 키 내용은 GitHub/메신저/ZIP에 올리지 않는다. 기존 키가 복구되더라도 후보·원문·검사 버전·정책·승인 유효기간이 모두 맞는지 확인해야 한다.
2. 복구 불가 시 팀장에게 새 실행 절차와 사용할 커밋/검사 버전을 확정받는다. 재현 기준선으로 Windows 실제 실행 이력이 있는 PR26 `aa0546ca2f31e264f614888aca4d3af082aab82b` / `ax-context-v15`를 선택할 수 있다. 이는 최신 기능의 일반 성능 검증이나 병합 승인과 다르다. PR27 이후 버전을 선택하면 해당 SHA와 checker 버전으로 새 생성·검사를 모두 수행하며 이전 검사 기록과 섞지 않는다. macOS에서의 CPU 테스트 통과는 이 Windows/CUDA 실측을 대체하지 않는다.
3. 같은 허용 합성 입력 `QA-NORMAL-01`의 원문 해시·개발 노출을 확인한다. 새 비공개 호스트 키를 안전하게 생성·보관하고 별도 출력 폴더에 실제 A.X를 실행한다. 이전 후보를 새 자연 출력으로 복사하거나 출처를 다시 만들지 않는다.
4. 새 후보의 규칙·문맥 검사를 수행한다. 실패·보류되면 원인과 원응답을 보존하고 승인 요청 대상으로 통과 처리하지 않는다.
5. 원문, 새 후보 전체, 검사, 코드/모델 revision, 후보 해시·버전, 정책을 팀장에게 전달한다. 승인 전 제공 실행은 `held`와 bundle 없음이어야 한다.
6. 팀장이 새 후보를 검토·승인한 뒤 해당 승인 기록을 정확히 같은 원문·후보·검사·정책에 연결한다. 재검사나 정책 변경으로 해시가 바뀌면 다시 승인받는다. 승인 유효기간 내에 `provided`와 설명 bundle·publication log를 확인한다. 승인을 AI나 실행자가 대신 작성하지 않는다.
7. #15 댓글 한 건에 커밋, 실행 ID, 후보 전체 해시·버전, 검사 ID·버전, 승인 근거, 승인 전후 결과, 제한 공유 로그 링크를 기록한다. 기존 C v3와 새 후보의 기록을 명시적으로 구분한다.

## CLI 실행 골격

아래 경로는 실행 담당자가 확정한 **새 실행 폴더** 기준이다. 호스트 키는 환경 변수 `CLUE_REVIEW_KEY`에 안전하게 설정하고 출력하지 않는다. `config.json`의 모델/코드 revision은 전체 SHA, 장비·정밀도·한도는 실제 설정이어야 한다. `policy.json`의 case/config/reviewer/TTL은 새 후보와 팀의 실제 승인 계정을 반영해야 한다.

```powershell
python -m clue infer --input inputs.json --config config.json --out run
python -m clue check --input inputs.json --candidate run/candidate.json --config config.json --out check
python -m clue publish --input inputs.json --candidate run/candidate.json --context-check check/context/check.json --policy policy.json --out before-review
```

다음 명령은 **실제 검토·승인 담당자가** 원문과 후보를 확인하며 실행한다. `review`의 화면 질문에 대한 응답을 자동으로 채우지 않는다.

```powershell
python -m clue review --input inputs.json --candidate run/candidate.json --context-check check/context/check.json --policy policy.json --out review
python -m clue publish --input inputs.json --candidate run/candidate.json --context-check check/context/check.json --policy policy.json --review review/review.json --out after-review
```

현석의 기존 A 후보 및 v15 승인 요청은 이 C 재실행과 별도다. 실제 기사 권리나 독립 평가 자료를 새로 확보했다고 기록하지 않는다.
