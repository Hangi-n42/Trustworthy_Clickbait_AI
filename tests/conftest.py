import pytest


@pytest.fixture
def article():
    return {
        "case_id": "synthetic-1",
        "source_group_id": "synthetic-g1",
        "body_version": "b1",
        "context_version": "c1",
        "title": "기업이 파산했다",
        "body": "기업은 파산 신청을 검토하고 있다.",
        "segments": [{"id": "p1", "start": 0, "end": 22}],
        "display_context": {"status": "absent", "text": ""},
        "rights": {"inference": True, "quotation": True},
        "exposure": {"purpose": "development", "reserved": False},
        "source_url": None,
        "data_origin": "synthetic",
    }


@pytest.fixture
def candidate(article):
    article["segments"][0]["end"] = len(article["body"])
    return {
        "analysis_id": "a1",
        "analysis_version": 1,
        "config_id": "cfg1",
        "case_id": article["case_id"],
        "body_version": "b1",
        "context_version": "c1",
        "scores": {"IG": 0, "SE": 0, "HCI": 2},
        "assessment_status": "assessable",
        "clickbait_label": "clickbait",
        "title_claim": "기업 파산 단정",
        "reason_codes": ["HCI_CERTAINTY_MISMATCH"],
        "reason": "검토를 확정으로 표현",
        "citations": [{"segment_id": "p1", "quote": article["body"]}],
        "conditions": ["검토 단계"],
        "limitations": ["외부 사실성 미검증"],
        "origin": "synthetic_control",
    }


@pytest.fixture
def policy():
    return {
        "enabled": True,
        "execution_mode": "synthetic_control",
        "config_id": "cfg1",
        "case_ids": ["synthetic-1"],
        "reviewers": {"tester": "reviewer"},
        "approval_ttl_seconds": 600,
    }
