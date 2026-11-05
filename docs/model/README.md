# CLUE 모델·검사·승인 CLI

현재 구현은 #10/#14의 로컬 최소 경로다. 허용된 기술 입력은 아직 미인계여서 실제 A.X 추론·팀원 교차 재현·팀 정책 승인은 미실행이다. 자동 테스트의 합성 데이터는 실제 기사·모델 결과가 아니다.

## 설치와 기본 검사 (PowerShell)

프로젝트 루트에서 실행한다. 코어 CLI는 표준 라이브러리만 사용한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m clue environment
```

추론은 별도 의존성이 필요하다. GPU용 torch 설치는 공식 PyTorch 설치 안내에서 실제 드라이버에 맞춰 진행하고, 설치된 버전과 CUDA 접근을 확인한다. 그 뒤 `python -m pip install -e '.[inference]'`로 모델 도구를 설치한다. 이 extra는 호환 범위이며 이 장비에서 추론 검증한 lock 파일이 아니다. 현재 PC는 RTX 4060 Ti 8GB이고 모델 실행 가능 여부는 아직 미확인이다. 다운로드·추론을 자동 실행하지 않는다.

실행 데이터·키·정책·응답은 저장소 밖 접근 제한 경로에 보관한다. Windows에서는 해당 폴더의 NTFS 권한을 승인된 운영자/검토 계정으로 제한해야 한다. HMAC 키와 정책 파일을 모델 입력·공유 로그에 넣지 않는다. 아래 경로는 사용자가 준비할 위치의 예시다.

```powershell
$env:PYTHONUTF8='1'
$casePath='D:\CLUE-private\inputs.jsonl'
$runPath='D:\CLUE-private\runs\run-001'
python -m clue validate --input $casePath --case-id DEV-001
python -m clue infer --input $casePath --case-id DEV-001 --config D:\CLUE-private\config.json --out $runPath
python -m clue check --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --out $runPath
```

config.json 예시:

```json
{"revision":"실제 Hugging Face 모델 commit SHA","code_revision":"실제 git commit SHA","precision":"4bit","max_new_tokens":1024}
```

공식 모델은 skt/A.X-4.0-Light로 고정한다. revision/code_revision을 실제 SHA로 채운다. 전체 본문+프롬프트+생성 예산이 16,384를 넘으면 자르지 않고 실패한다. 입력/출력 토큰·생성 시간·torch 할당 최대 메모리·모델 배치·라이브러리 버전을 manifest에 남긴다. torch peak는 프로세스의 전체 GPU 메모리나 전력·실서비스 지연을 뜻하지 않는다. OOM/의존성/파싱 오류는 manifest의 stage/error에서 확인한다. 재시도는 원 디렉터리를 덮어쓰지 않고 새 run 경로로 실행한다.

## 사람 검토와 제공

팀장이 확정한 정책을 접근 제한 경로에 저장한다. 기본은 비활성으로 준비한다.

```json
{"enabled":false,"config_id":"manifest config를 canonical JSON SHA256한 값","case_ids":["DEV-001"],"reviewers":{"실제 Windows 로그인 이름":"승인된 검토자"},"approval_ttl_seconds":600}
```

`config_id`는 candidate.json의 값을 확인해 범위 승인 후 정책에 대조한다. 승인된 로컬 시험 범위에 한해 운영자가 enabled를 true로 전환한다. 계정은 `python -c "import getpass; print(getpass.getuser())"`로 확인한다. OS 계정과 환경을 신뢰하는 단일 호스트 시연용이며 외부 서비스 인증이나 악의적 로컬 운영자 방어는 구현하지 않았다. 같은 운영 계정에서 개발자와 검토자를 서로 독립된 인증 주체라고 주장하지 않는다.

운영자가 최소32자의 난수 키를 접근 제한된 환경 변수 CLUE_REVIEW_KEY에 **infer 실행 전부터** 주입한다. 키가 없으면 추론 출처 서명과 승인을 만들 수 없다. 추론/검토/제공은 같은 키를 사용한다. 키는 원문/프롬프트에 넣지 않는다.

정책의 execution_mode 기본값은 natural이다. 이 모드는 호스트 추론의 서명된 출처 기록 또는 유효한 수정 계보가 있는 후보만 허용한다. 합성 제어 시험만 execution_mode를 synthetic_control로 명시하며 candidate origin도 synthetic_control이어야 한다. 제공 결과에는 mode와 origin이 포함되어 실제 A.X 결과로 오인하지 않게 한다. 로컬 키를 가진 운영자를 신뢰하므로 원격 하드웨어 증명은 아니다.

```powershell
python -m clue review --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --policy D:\CLUE-private\policy.json --out $runPath
python -m clue publish --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --policy D:\CLUE-private\policy.json --review "$runPath\review.json" --out $runPath
```

review는 원문 확인 후 READ를 입력해야 후보를 보여준다. 5개 문맥 확인·결정·사유를 기록한다. 이는 실제 원문 이해를 기계적으로 증명하지 않으므로 독립 검토 기록과 팀 확인이 필요하다. 검토 인터페이스에는 민감 원문/후보가 표시된다. publish만 사용자 제공 결과다. held 출력에는 미승인 후보 설명을 넣지 않는다. 종료 코드 0=해당 명령 성공, 2=보류/실패다.

신호 없음도 근거와 승인·한계를 필요로 한다. 본문/문맥/후보/정책 변경 시 이전 승인은 무효다. 사람 수정은 새 분석 버전으로 보존하고 check/review/publish를 다시 실행한다. 정책/원문 경로는 CLI 호출마다 최신 로컬 사본을 읽는다. 뉴스 공급자 변경 감지·외부 캐시 철회는 아직 구현하지 않았다.

후보를 직접 편집하면 출처 서명이 무효가 된다. 변경할 설명/점수/근거 필드만 edits.json에 넣고 다음 명령으로 새 버전과 부모 기록을 만든다. 기존 버전을 덮어쓰지 않으며 새 버전은 check/review/publish가 다시 필요하다.

```powershell
python -m clue revise --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --edits D:\CLUE-private\edits.json --out D:\CLUE-private\revisions\revision-002
```

## 팀 인계

민건님: contracts.md와 입력의 필드/문단 위치/권리·노출·예약 그룹을 대조한다. 현기님: 같은 환경에서 실제 infer부터 승인 제공과 무승인/없는 인용/버전 변경 보류를 재현한다. 현재 두 팀원의 확인 결과는 없다. #10/#14 C1~C6 대조표는 limitations.md에 있다. 실제 기록을 확보한 뒤 이슈의 완료 보고 양식으로 근거를 작성하며 자동 종료하지 않는다.
