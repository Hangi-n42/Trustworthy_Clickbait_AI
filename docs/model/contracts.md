# 기술 인계 계약 v0.1

이 형식은 구현 초안이다. #8/#9의 팀 대조·수락 기록은 아직 없다.

입력은 JSON 객체 또는 JSONL이다. JSONL 선택은 case_id로 정확히 1건만 허용한다.

```json
{
  "case_id": "DEV-001", "source_group_id": "GROUP-001",
  "body_version": "sha256-or-version", "context_version": "context-v1",
  "title": "표시된 전체 제목", "body": "전체 본문",
  "segments": [{"id": "p1", "start": 0, "end": 5}],
  "display_context": {"status": "absent", "text": ""},
  "rights": {"inference": true, "quotation": true},
  "exposure": {"purpose": "development", "reserved": false},
  "source_url": null
}
```

start/end는 Python 문자열의 유니코드 코드포인트 인덱스이며 end 제외다. 문단 ID는 해당 본문 버전 안에서 유일하다. 공백 외 모든 본문은 겹치지 않는 문단 구간에 포함되어야 한다. 실제 소개가 있으면 present와 원문 소개를 기록한다. 미확보 문맥은 추론 입력으로 승인하지 않는다. source_url 미확보는 null로 남긴다. 위 예시의 실제 인덱스는 인계 본문으로 다시 산정한다.

정답/선정상 예상 유형/판정자 라벨 필드는 입력에 넣지 않는다. 허용 필드 외 항목은 거부하므로 별도 manifest의 권리·추출·노출 세부 정보는 인계 기록에서 관리한다. 권리 boolean 자체는 권리 확인 증거가 아니며 민건님의 사용 범위 기록과 연결해야 한다. 기본 경로는 개발용 미예약 입력을 사용한다. 평가 전용 `validate/infer/check --evaluation`은 `purpose=evaluation, reserved=true`의 예약 입력을 사용하며 제공 게이트는 개발용 입력만 허용한다. 노출 상태는 호스트 기록에 보존하고 모델 프롬프트에서는 제외한다.

data_origin은 synthetic/permitted_dataset/unconfirmed 중 선택 가능한 출처 메타데이터이며 생략하면 unconfirmed다. 이 값만으로 자료 사용 권리나 독립성을 인증하지 않는다. 모델에 전송할 때는 전체 본문을 full_body_segments(id/start/end/text/separator_before)와 body_suffix로 무손실 표현하고, 원본 본문·실제 전송 메시지·해시를 요청 기록에 함께 보존한다.

모델 후보는 scores(IG/SE/HCI), assessment_status, clickbait_label, title_claim, reason_codes, reason, citations(segment_id/quote), conditions, limitations를 필수로 가진다. null 축은 undetermined이고, 판정 가능한 축은 2 우선·1 경계·모두0 미검출 순서다. 모델이 준 ID/버전/승인 권한은 신뢰하지 않는다. 분석 ID/버전/config_id/origin은 호스트가 부여한다. 파싱 실패·출력 한도 도달 시 후보 파일을 생성하지 않는다. `undetermined`에서만 빈 인용 배열을 허용하고, 유효한 후보와 `held/undetermined`를 함께 저장한다.

검사 기록은 article/candidate 해시와 인용·위치·버전 오류 목록을 갖는다. 자동 문맥 기록은 기사·후보 해시, 검사 구성, 제목 지지 여부, 항목별 근거 위치·사유와 상태를 담는다. 불일치·판단 불가·검사 실패는 보류다. subject/scope/negation/conditions/certainty의 사람 확인을 별도로 기록한다. approve/hold 결정은 OS 계정·검토자·시각·사유·대상 해시·정책 해시에 묶여 서명된다. 미해결 borderline은 공개 보류한다. 수정한 후보는 analysis_version을 증가시키고 새 검사·검토를 수행한다.

게이트는 최신 입력·후보·정책에 대해 검사를 다시 수행한다. 승인 없거나 변조/만료/버전·본문·문맥·정책 변경, 권한 불일치, 자동 검사 누락·실패·변경 또는 사람 문맥 미확인, 비활성 정책, 지원 범위 밖이면 held다. provided는 신호·이유·인용·조건·한계·버전을 모두 포함한다. 로그 저장이 실패하면 사용자 출력은 보류다.
