# 기록의 의미와 한계

**이 폴더에는 과거 데이터 집계와 문서 검사 기록만 포함. 서비스 시험 결과는 아직 없음.**

| 파일 | 의미 | 한계 |
|---|---|---|
| [data_audit_summary.json](data_audit_summary.json) | 9월 18일·20일 감사의 집계만 추출 | 신규 감사 아님. 기사 예시 제외. EC 범주가 투자 관련 기사 전체를 대표하지 않음 |
| [local_source_manifest.json](local_source_manifest.json) | 대회 제공 원본의 경로·크기·해시 | 파일 식별용. 재배포 허가나 모델 성능 증거 아님 |
| [service_plan_document_qa_2026-10-01.json](service_plan_document_qa_2026-10-01.json) | 기획서 11쪽의 기존 출력 검사 기록 | `basekit_updated: false`는 당시 기획서 검토 시점의 기록. 후속 Basekit 정합화 상태를 뜻하지 않음 |
| [basekit_document_qa_2026-10-01.json](basekit_document_qa_2026-10-01.json) | Basekit 7개·47쪽의 기존 내용·출력 검사 | 모델·사용자·운영 시험 결과 아님 |
| [basekit_visual_review_2026-10-01.json](basekit_visual_review_2026-10-01.json) | 기존 Word·흐름도 해시와 페이지 검토 기록 | 새 파일에 자동 승계 불가. 원래 렌더 폴더는 외부 로컬 백업에 보존 |
| [repository_cleanup_2026-10-01.json](repository_cleanup_2026-10-01.json) | 원본 보존·문서 재생성·검사 도구·백업 확인 | 서비스 시험이나 새 시각 승인 아님 |

- 기사 제목·본문 발췌를 포함한 기존 데이터 감사 원본 4개는 로컬 보존, Git 제외.
- `render_dir`은 당시 작업 폴더 기준의 보존 기록이며 clone에서 열리는 경로가 아님.
- 새 렌더는 `docs/_work/`에 생성. [재현 도구](../../tools/README.md) 참조.
- 문서를 수정하면 새 렌더·전 페이지 검토 후 날짜와 해시를 포함한 새 검사 기록 작성.
- 본선 시험 증빙은 중앙 등록부의 시험 ID·실행 조건·원문 버전·실패·재시험과 연결하여 별도 등록.

## 현재 파일과 최신 검토

- [현재 문서 목록](document_inventory_2026-10-04.json): 현재 공유 경로와 기존 검토 기록의 해시 연결.
- [기획서 1·2절 검토](service_plan_sections12_review_2026-10-04.json), [3~9절 검토](service_plan_sections39_review_2026-10-04.json).
- [BK01·BK02 배치 검토 이력](bk01_bk02_layout_review_2026-10-04.json): 10월4일 당시 파일의 검토 기록. 현재 파일 연결은 문서 목록 참조.
- [문서 단일화 기록](preliminary_consolidation_2026-10-04.json): 중복 제거·과거본 이동. 정책 변경·서비스 시험 아님.
- 이전 복사·이동 기록의 경로는 해당 작업 당시 위치. 현재 문서 목록을 통해 새 경로 확인.
- 과거 검토 기록은 변경하지 않으며, 현재본에 대한 승인으로 자동 승계하지 않음.

- [기획서 링크 이동 점검](service_plan_link_relocation_2026-10-04.json): 링크 대상 3개 수정 후 23쪽 렌더 이미지가 이전 검토본과 동일함을 확인.

- [BK03~07 예선 계획서 검토](bk03_07_preliminary_review_2026-10-06.json): 공식 양식·연결·예정 증빙·페이지 검토. 본선 실행 증빙 및 자동 운영 승인과 구분.

- [BK03~07 문장·페이지 배치 검토](bk03_07_editorial_layout_review_2026-10-06.json): 문장 교정·작성 안내 제거·전 페이지 시각 검수 및 서식 보존 대조. 원본 백업 보존, 현재 공유본 해시는 문서 목록 참조.

- [기획서 문장 교정 검토](service_plan_editorial_review_2026-10-06.json): 조건·권한 명확화, 작성 상태 갱신, 중복 축약 및 MD·Word 동기화. 기존 서식 보존 대조와 27쪽 시각 검토. 서비스 시험 아님.

- [팀원 데이터 분석 출처·수치 범위](team_data_analysis_2026-10-05.json): 보고서 관측치와 재현 한계. 독립 재집계·서비스 시험 증빙 아님.
- [데이터·기획·BK03~07 정합성 보완 검토](data_plan_alignment_review_2026-10-06.json): 조건부 추가 생성·수집, 입력·분할·표시·감독 연결 및 기존 양식 보존 확인.

- [기획서·BK01~07 정합성 수정 검토](plan_basekit_consistency_review_2026-10-06.json): 입력 수용·표시 상태·감독 범위·사용자 시험 정의 통일. 8개 Word의 텍스트 외 서식 구조 보존, MD·Word 대조 및 연결 검사. 전체 페이지 모음과 선택 페이지 확대 확인이며 전 페이지 원본 배율 검토와 구분. 서비스 시험 미실행.
