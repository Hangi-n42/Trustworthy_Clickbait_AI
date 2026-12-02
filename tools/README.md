# CLUE 실행과 검증 도구

## v3.3 모델과 파이프라인 준비

~~~sh
python -m pip install -e ".[inference,test]"
python tools/prepare_models.py --out .clue-private/models
export AX_DIR="$PWD/.clue-private/models/ax"
export NLI_DIR="$PWD/.clue-private/models/nli"
python -m clue --help
python -m pytest -q
python -m clue demo --out .clue-private/first-demo
~~~

- 저장소에 고정된 파일 체크섬과 배포 리비전으로 로컬 모델 검증. 위 다운로드에는 기사 입력이 필요하지 않음. 추론은 로컬 전용.
- 제목 전체 문맥과 주장별 인용 검사의 재현 조건, 후보 비교 및 제출 결과는 [전체 기사 실험 기록](../docs/final_round/evidence/ARTICLE_JUDGE_AND_CLAIMS.md) 참조. 예전 ② 문장 최고점 경로 재현은 준비·실행 모두에 `--legacy-sentence-judge` 지정.
- 실제 개발 기사 재구성·추론·보정·검토 기록은 [개발 실행 안내](../docs/final_round/evidence/IMPLEMENTATION.md) 참조.
- 실제 사람 판정·검토 예산이 확보된 뒤 실행하는 연구 절차는 [정책 비교 자료 계약](../docs/final_round/evidence/POLICY_INPUTS.md) 참조.

## 예선 원본 검사

예선 보관본의 Word·연결표·제출 당시 해시를 확인할 때만 사용.

~~~sh
python -m pip install -r tools/requirements-docs.txt
python tools/check_documents.py
~~~

## PDF와 페이지 렌더

외부 `render_docx.py`와 해당 변환 런타임 필요. 이 저장소에는 렌더러 미포함.

```sh
.venv/bin/python tools/render_documents.py \
  docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.docx \
  docs/preliminary_v0.1/basekit/BK*.docx \
  --renderer "$DOCX_RENDERER" \
  --output-dir docs/preliminary_v0.1/_work/render-new
```

- 필요한 경우 `--fontconfig`로 한글 글꼴 설정 지정.
- 출력: PDF·페이지 PNG·로그·입력 해시. 전 페이지 검토 후 기록 작성.
- 새 해시만 기록하여 이전 시각 승인을 승계하지 않도록 주의.

## 데이터 집계

```sh
python3 tools/profile_competition_data.py \
  --aihub "$AIHUB_DATA_DIR" \
  --webis "$WEBIS_DATA_DIR" \
  --output data/profiles/local-audit.json
```

- [로컬 원본 준비](../docs/LOCAL_SOURCES.md) 후 실행. 대용량 전체 읽기를 포함하므로 문서 검사 때 자동 실행하지 않음.
- 원문 라벨 감사이며 의미 재판정·모델 추론이 아님.
- 기사 발췌·개인 경로를 포함한 결과는 로컬 보존. 공유 시 별도 집계 사용.
