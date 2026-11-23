# CLUE 모델·검사·승인 CLI

v3.1 개발용 DQ-1 확률 추출과 문장 번호 인용 명령은 [J-AX 실행 결과와 재현 방법](jax-dq1-probe.md)에 정리했다.

현재 구현은 #10/#14의 로컬 최소 경로다. 실제 A.X를 GPU에서 실행한 합성 기사 점검까지 수행했다. 전체 스모크는 긴 사례의 판단 불가로 미통과이며 세부 결과는 local-smoke-results.md 참조. 허용 데이터 입력·팀원 교차 재현·팀 정책 승인은 아직 미확보다. 합성 자료의 실제 모델 응답과 자동 테스트 fixture를 구분한다.

자동 문맥 검사는 아래 `check --config`에서 실행한다. 자연 출력의 제공에는 같은 기사·후보에 대한 자동 검사 통과와 사람의 사전 승인이 모두 필요하다. #13 독립 참조 비교와 운영 수용은 별도 검증 항목이다.

## 설치와 기본 검사 (PowerShell)

프로젝트 루트에서 실행한다. 코어 CLI는 표준 라이브러리만 사용한다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m clue environment
```

Windows 11 / Python 3.11 / RTX 4060 Ti 8GB에서 PyTorch 2.7.1+cu128의 CUDA 텐서 연산과 bitsandbytes 0.50.2의 NF4 연산을 확인했다. 추론 도구는 Transformers 4.57.6·Accelerate 1.15.0이다. 실제 설치 버전은 requirements-windows-lock.txt에 고정했다. 동일 환경의 재설치는 **아래 순서로 하나씩 완료한 뒤** 다음 명령을 실행한다. 다른 GPU/OS에서 같은 성공을 보장하는 lock은 아니다.

```powershell
.\.venv\Scripts\python.exe -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r docs/model/requirements-windows-lock.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m pip check
```

추론 extra는 일반 호환 범위다. 기존 CUDA 설치 도중에 다른 pip 설치를 겹치거나, 검증 없이 CPU 빌드로 교체하지 않는다.

## 실제 모델과 합성 기사 점검

실제 A.X 생성과 자동 검사에는 `xgrammar==0.2.9`이 필요하다. Windows 잠금 목록에 포함되어 있으며, 별도 MPS 환경에는 `python -m pip install xgrammar==0.2.9`으로 설치한다. 디코딩 시 JSON 구조를 제한하고, 생성 이후의 원문 근거와 제공 조건은 기존 검사를 적용한다.

모델은 공식 skt/A.X-4.0-Light의 `ba21c20ea1b31ded1ec3e2fb432335077dc4be98` 리비전을 사용한다. 다운로드 캐시/원응답은 Git 제외 경로에 보존한다.

```powershell
$env:HF_HOME=Join-Path (Get-Location) '.clue-private/huggingface'
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('skt/A.X-4.0-Light', revision='ba21c20ea1b31ded1ec3e2fb432335077dc4be98', allow_patterns=['*.json','*.txt','*.safetensors'], max_workers=3)"
# 모든 파일의 다운로드가 완료된 이후 로컬 파일만 사용한다.
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$smokeOut=Join-Path '.clue-private/smoke' (Get-Date -Format 'yyyyMMdd-HHmmss')
.\.venv\Scripts\python.exe -X utf8 tools/run_model_smoke.py --revision ba21c20ea1b31ded1ec3e2fb432335077dc4be98 --placement cpu_head --wall-timeout 180 --out $smokeOut
```

명령은 직접 작성한 합성 기사 두 건을 실제 A.X로 추론한다. 입력은 data_origin=synthetic, 출력 출처는 실제 모델 생성임을 별도로 기록한다. 사람 승인 없이 제공이 보류되는지 확인하며, 승인이나 데이터셋 정확도·사용자 효과를 생성하지 않는다. summary.json과 사례별 manifest·원응답·검사를 확인한다. 정규화·근거 검사·무승인 보류 중 하나라도 실패하면 종료 코드2다. 최초 실행 시 CLUE_REVIEW_KEY가 없으면 프로세스 안에서만 쓸 임시 키를 만들고 기록하지 않으므로, 그 후보를 나중에 승인용으로 재사용할 수 없다. 운영 검토를 하려면 별도 접근 제한 키를 제공하고 새 실행부터 수행한다.

각 사례는 별도 프로세스로 실행해 GPU 자원을 회수한다. --wall-timeout은 로딩 포함 프로세스 제한이며 초과 시 자신이 만든 프로세스 트리만 종료한다. 내부 max_generation_seconds=120은 토큰 단계 사이에 확인하는 제한으로, 초기 연산을 즉시 끊는 보장이 아니다. cpu_head는 출력층 가중치를 CPU 메모리에 오프로딩하는 배치이며, auto 옵션보다 항상 빠르다는 뜻이 아니다. 현재 8GB 장비에서는 이 구성으로 두 사례가 각각 약36초·52초에 끝났다. 새 입력의 긴 본문은 별도로 검증해야 한다.

실행 데이터·키·정책·응답은 저장소 밖 접근 제한 경로에 보관한다. Windows에서는 해당 폴더의 NTFS 권한을 승인된 운영자/검토 계정으로 제한해야 한다. HMAC 키와 정책 파일을 모델 입력·공유 로그에 넣지 않는다. 아래 경로는 사용자가 준비할 위치의 예시다.

```powershell
$env:PYTHONUTF8='1'
$casePath='D:\CLUE-private\inputs.jsonl'
$runPath='D:\CLUE-private\runs\run-001'
python -m clue validate --input $casePath --case-id DEV-001
python -m clue infer --input $casePath --case-id DEV-001 --config D:\CLUE-private\config.json --out $runPath
python -m clue check --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --config D:\CLUE-private\config.json --out $runPath
```

config.json 예시:

```json
{"revision":"실제 Hugging Face 모델 commit SHA","code_revision":"실제 git commit SHA","precision":"4bit","double_quant":true,"placement":"cpu_head","max_new_tokens":512,"max_generation_seconds":120}
```

공식 모델은 skt/A.X-4.0-Light로 고정한다. revision/code_revision을 실제 SHA로 채운다. 전체 본문은 문단별 id/text와 원래 공백 구간을 함께 전달하며 원본 그대로 복원되는지 검사한다. 실제 전송 표현과 변하지 않은 원본은 요청 기록에 별도로 남긴다. 본문+프롬프트+생성 예산이 16,384를 넘으면 자르지 않고 실패한다. 입력/출력 토큰·생성 시간·torch 할당 최대 메모리·모델 배치·라이브러리 버전을 manifest에 남긴다. torch peak는 프로세스의 전체 GPU 메모리나 전력·실서비스 지연을 뜻하지 않는다. 정확한 JSON 코드 블록 하나의 포장만 정규화하고 transforms에 기록하며, 잘못된 점수·필드·인용을 생성해 보정하지 않는다. OOM/의존성/파싱 오류는 manifest의 stage/error에서 확인한다. 재시도는 원 디렉터리를 덮어쓰지 않고 새 run 경로로 실행한다.

`infer`의 `held`는 정상적으로 기록한 판단 불가다. 종료 코드는 0이며 후보·원응답·보류 사유를 확인할 수 있다. 문법·필수 필드 오류는 `failed`와 종료 코드 2로 구분한다.

`check --config`는 ① 후보 미열람 제목·본문 HCI 대조 ② 원래 제목과 후보 제목 의역·추가 문구 및 조건별 역할 대조 ③ 전체 원문과 후보 설명 검사를 순서대로 실행한다. 검사 중 한 번 로딩한 A.X를 재사용한다. 조건이 있고 세 요청에서 보류 사유가 없으면 별도 조건 교차 검사를 추가한다. 조건 역할 누락·교차 검사 불일치·판단 불가·실패는 보류한다. 자동 검사기는 원문 위치를 확인하고 해당 위치의 텍스트를 내부 증빙에 복사한다. 검사 모델의 자유 문장은 원응답에만 보존하고, 판정 기록에는 고정 사유와 원문 위치를 함께 둔다. `--config` 없이 호출하면 규칙 검사만 실행한다. 새 출력 경로에서 검사하고 이전 검사기 버전의 승인은 다시 받는다.

독립 평가용 예약 입력은 `validate/infer/check --evaluation`으로만 처리한다. 사용 절차와 실제 비교 결과는 [문맥 검사 검증 및 독립 평가](context-evaluation.md)에 정리했다.

## 사람 검토와 제공

팀장이 확정한 정책을 접근 제한 경로에 저장한다. 기본은 비활성으로 준비한다.

```json
{"enabled":false,"config_id":"manifest config를 canonical JSON SHA256한 값","case_ids":["DEV-001"],"reviewers":{"실제 Windows 로그인 이름":"승인된 검토자"},"approval_ttl_seconds":600}
```

`config_id`는 candidate.json의 값을 확인해 범위 승인 후 정책에 대조한다. 승인된 로컬 시험 범위에 한해 운영자가 enabled를 true로 전환한다. 계정은 `python -c "import getpass; print(getpass.getuser())"`로 확인한다. OS 계정과 환경을 신뢰하는 단일 호스트 시연용이며 외부 서비스 인증이나 악의적 로컬 운영자 방어는 구현하지 않았다. 같은 운영 계정에서 개발자와 검토자를 서로 독립된 인증 주체라고 주장하지 않는다.

운영자가 최소32자의 난수 키를 접근 제한된 환경 변수 CLUE_REVIEW_KEY에 **infer 실행 전부터** 주입한다. 키가 없으면 추론 출처 서명과 승인을 만들 수 없다. 추론·자동 검사·검토·제공은 같은 키를 사용한다. 키는 원문/프롬프트에 넣지 않는다.

정책의 execution_mode 기본값은 natural이다. 이 모드는 호스트 추론의 서명된 출처 기록 또는 유효한 수정 계보가 있는 후보만 허용한다. 합성 제어 시험은 정책 `execution_mode=synthetic_control`, 기사 `data_origin=synthetic`, 후보 `origin=synthetic_control`을 모두 요구한다. 제공 결과에는 mode와 origin이 포함되어 실제 A.X 결과로 오인하지 않게 한다. 로컬 키를 가진 운영자를 신뢰하므로 원격 하드웨어 증명은 아니다.

```powershell
python -m clue review --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --policy D:\CLUE-private\policy.json --out $runPath
python -m clue publish --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --policy D:\CLUE-private\policy.json --review "$runPath\review.json" --out $runPath
```

review는 원문 확인 후 READ를 입력하면 자동 검사 기록과 후보를 보여준다. 5개 문맥 확인·결정·사유를 기록한다. review와 publish는 기본으로 출력 폴더의 `context/check.json`을 읽으며, 별도 경로는 `--context-check`로 지정한다. 이는 실제 원문 이해를 기계적으로 증명하지 않으므로 독립 검토 기록과 팀 확인이 필요하다. 검토 인터페이스에는 민감 원문/후보가 표시된다. publish만 사용자 제공 결과다. held 출력에는 미승인 후보 설명을 넣지 않는다. 종료 코드 0=해당 명령 성공, 2=보류/실패다.

신호 없음도 근거와 승인·한계를 필요로 한다. 본문·문맥·후보·정책·자동 검사 기록이 바뀌면 이전 승인은 무효다. 중복 키가 있는 모델 응답은 파싱 실패로 기록한다. 이전 검사기 버전의 기록은 다시 검사하고 승인해야 제공할 수 있다. 사람 수정은 새 분석 버전으로 보존하고 check/review/publish를 다시 실행한다. 정책/원문 경로는 CLI 호출마다 최신 로컬 사본을 읽는다. 뉴스 공급자 변경 감지·외부 캐시 철회는 아직 구현하지 않았다.

후보를 직접 편집하면 출처 서명이 무효가 된다. 변경할 설명/점수/근거 필드만 edits.json에 넣고 다음 명령으로 새 버전과 부모 기록을 만든다. 기존 버전을 덮어쓰지 않으며 새 버전은 check/review/publish가 다시 필요하다.

```powershell
python -m clue revise --input $casePath --case-id DEV-001 --candidate "$runPath\candidate.json" --edits D:\CLUE-private\edits.json --out D:\CLUE-private\revisions\revision-002
```

## 팀 인계

민건님: contracts.md와 입력의 필드/문단 위치/권리·노출·예약 그룹을 대조한다. 현기님: 같은 환경에서 실제 infer부터 승인 제공과 무승인/없는 인용/버전 변경 보류를 재현한다. 현재 두 팀원의 확인 결과는 없다. #10/#14 C1~C6 대조표는 limitations.md에 있다. 실제 기록을 확보한 뒤 이슈의 완료 보고 양식으로 근거를 작성하며 자동 종료하지 않는다.
