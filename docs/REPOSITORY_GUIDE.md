# 저장소 관리 기준

**최신 기준은 한 곳에서 관리하고, 원천 자료·임시 산출물은 Git 외부에 보존.**

| 구분 | 위치 | 관리 방법 |
|---|---|---|
| 서비스 기획 | `docs/preliminary_v0.1/INVESTMENT_NEWS_SERVICE_PLAN.md` | 내용 원본. Word는 배포용 사본 |
| 판정 기준 | `docs/preliminary_v0.1/CLICKBAIT_DEFINITION_AND_CRITERIA.md` | 정의·축·라벨·보류 조건 원본 |
| 영향·위험·시험 | `docs/preliminary_v0.1/02_registry.json` | Basekit 연결 관계의 중앙 기준 |
| Basekit·공유 사본·흐름도 | `docs/preliminary_v0.1/` | 현재 기획·규칙과 BK01~07의 보유 최신 Word 단일 관리. 미완성 BK도 basekit에 유지 |
| 과거 그림 | `docs/archive/2026-10-01-planning-assets/` | 현재 기획에서 미사용. 역사 자료로 보존 |
| 집계·검사 기록 | `docs/evidence/` | [기록별 의미와 한계](evidence/README.md) 확인 |
| 과거 기획·멘토링 | `docs/archive/` | 역사 자료. 현행 정책으로 인용 금지 |
| 문서·데이터 도구 | `tools/` | 경로 인자 사용. 개인 절대 경로 등록 금지 |
| 대회 원본·데이터 | `informations/`, `Basekit v1.1/`, `data/` | 로컬 보존. [확보 안내](LOCAL_SOURCES.md) 참조 |
| 렌더·작업 부산물 | `docs/**/_work/`, `docs/planning_qa/` | Git 제외. 필요한 검사 기록만 별도 추출 |

## 수정과 등록 순서

1. 기획·정의 변경 시 담당자가 변경 사유·영향·미확정 사항 검토.
2. 등록부의 정책·연결 갱신. 원본과 작업본의 출처·검토 해시 구분. 공식 Word는 직접 편집하고 과거 생성기로 덮어쓰지 않음.
3. 새 작업 폴더에서 변경본 확인 후 단일 관리본 교체. Basekit Markdown 사본은 관리 대상에서 제외. 문서 출력 검사는 서비스 시험과 구분.
4. Word·그림 변경 시 다시 렌더하고 모든 페이지 확인. 새 해시·검토 기록을 남김.
5. 필요한 경로만 명시해 `git add`. `git diff --cached --stat`와 본문 확인 후 커밋.

## 2026-10-04 단일화

- 현재 기획·정의·작성 규칙은 `preliminary_v0.1`에서만 관리. 동일 문서의 docs 루트 사본 제거.
- BK01~07·매트릭스는 `preliminary_v0.1/basekit`에 보관. BK03~07은 보유 최신 Word(v0.2) 복구. 이전 그림만 archive로 분리.
- BK Word·Excel 파일은 내용 변경 없이 이동. 기획서 Word는 상대 링크 대상만 수정하고 23쪽 렌더 동일 확인. 과거 검토 기록은 원래 경로·해시 그대로 보존.
- 기획서 MD와 Word는 수정 원본·배포 출력으로 함께 유지. 이것은 역할이 다른 산출물이며 불필요한 사본과 구분.
- `tools/build_basekit.py` 과거 생성기 제거. 공식 Word 직접 편집과 현행 문서 검사 방식 적용.

## 2026-10-01 정리 내역

- 최신 기획·정의·중앙 등록부·7개 Basekit Word 본문 보존.
- 9월 18일 통합 기획과 9월 20일 멘토링 산출물을 날짜별 archive로 이동.
- `meeting/9.20`의 동일 파일 3개를 해시 비교 후 제거. archive에 단일 보관.
- 임시 문서·렌더·이전 사본은 작업 폴더 밖으로 백업 후 정리.
- 중복 작업 폴더의 559개 파일 약 123.7MB를 백업과 재대조 후 제거. 상세 목록은 백업의 `CLEANUP_MANIFEST.json`에 보존.
- 기존 문서·도구 610개를 외부 폴더에 복사하고 SHA-256 대조 완료. 백업 내 `BACKUP_MANIFEST.json`으로 복구 가능.
- 로컬 백업 폴더명: `Trustworthy_Clickbait_AI_local_backup_20261001-232917`. 프로젝트와 같은 상위 디렉터리. 팀 공유본에 포함되지 않음.
- 원천 데이터·대회 제공 원본·기존 `.git`과 Codex 체크포인트는 보존.

## 주의할 구분

- 새 clone에는 제외 자료와 예전 페이지별 렌더가 없음. 재생성에 필요한 원본은 별도 준비.
- 과거 QA 기록의 해시 일치는 당시 검토본 보존을 뜻함. 새 문서 검토나 모델 정확도 증거가 아님.
- `.gitignore`는 기존 Git 이력을 삭제하지 않음. 기존 대용량 Git 저장소를 줄이려고 체크포인트를 직접 삭제하지 않음.
- 권한·이용 조건이 확인되지 않은 원본을 Git에 추가하지 않음. 필요한 팀 공유는 허용된 별도 경로로 진행.
