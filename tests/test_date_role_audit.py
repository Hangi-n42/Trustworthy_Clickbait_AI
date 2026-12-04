import json

import pytest

from clue.core import digest
from tools.article_study.date_role_audit import compare, main


def audit(body, target=2):
    article = {
        "case_id": "synthetic",
        "title": "한빛시는 솔빛교통 감면 제도를 시행한다",
        "version": "1",
        "body": "한빛시는 솔빛교통 감면 제도를 안내했다. " + body,
        "local_inference": True,
        "quotation": False,
    }
    return article["body"], compare(article, [1], target)


@pytest.mark.parametrize(
    ("start", "end", "separator", "closing"),
    [
        ("2021년 9월", "2024년 1월 말", "부터 ", "까지"),
        ("’21.9월", "’24.1월말", "부터 ", "까지"),
        ("5월 1일", "7월 31일", "~", ""),
        ("올해", "내년", "부터 ", "까지"),
    ],
)
def test_eligibility_period_keeps_both_endpoints_in_one_role(
    start, end, separator, closing
):
    full = start + separator + end + closing
    text, result = audit(f"솔빛교통 감면 대상 기간은 {full}로 정했다.")
    (role,) = result["roles"]
    assert len(result["plain_dates"]) == 2
    assert role["role"] == "eligibility_period"
    assert role["review_candidate"]
    assert text[slice(*role["date_span"])] == full
    assert text[slice(*role["period_start_span"])] == start
    assert text[slice(*role["period_end_span"])] == end
    if start.startswith("’"):
        assert [text[slice(*d["date_span"])] for d in result["plain_dates"]] == [
            start,
            end.removesuffix("말"),
        ]


def test_period_does_not_replace_a_distinct_repayment_cutoff():
    body = (
        "솔빛교통 감면 대상 기간은 3월 1일부터 5월 1일까지다. "
        "솔빛교통 감면 대상은 6월 말까지 전액 상환한 이용자로 한정한다."
    )
    _, result = audit(body)
    assert [r["role"] for r in result["roles"]] == [
        "eligibility_period",
        "eligibility_cutoff",
    ]
    assert [r["source"] for r in result["roles"]] == ["target", "after"]


@pytest.mark.parametrize(
    "body",
    [
        "솔빛교통 감면을 5월부터 시행한다. 6월까지 안내한다.",
        "솔빛교통 감면을 5월부터 시작하고 6월까지 안내한다.",
        "솔빛교통 감면은 5월부터 시행하며 6월에 점검한다.",
    ],
)
def test_unrelated_dates_do_not_form_a_period(body):
    _, result = audit(body)
    assert len(result["roles"]) == 2
    assert all("period_start_span" not in r for r in result["roles"])


def test_other_event_eligibility_period_stays_visible_without_linking_to_title():
    _, result = audit("바다시는 새샘체육 지원 대상 기간을 5월부터 7월까지로 정했다.")
    (role,) = result["roles"]
    assert role["role"] == "eligibility_period"
    assert not role["review_candidate"]


def test_diagnostic_omits_the_already_selected_anchor_dates():
    article = {
        "case_id": "synthetic",
        "title": "솔빛교통 감면 제도",
        "version": "1",
        "body": "솔빛교통 감면을 5월 1일에 발표했다. 솔빛교통 감면은 7월 1일부터 시행한다.",
        "local_inference": True,
        "quotation": False,
    }
    out = compare(article, [1], 2)
    assert [row["sentence"] for row in out["plain_dates"]] == [2]
    assert [row["sentence"] for row in out["roles"]] == [2]


def test_dates_with_a_shared_qualifier_keep_the_clause_context():
    _, result = audit(
        "솔빛교통 감면 대상은 5월 1일 또는 6월 1일 이전에 등록한 시민으로 한정한다."
    )
    first, last = result["roles"]
    assert first["role"] == "unknown"
    assert last["role"] == "eligibility_cutoff"
    assert last["review_candidate"]


def test_cli_binds_output_to_the_exact_input_and_protects_the_file(
    tmp_path, monkeypatch
):
    article = {
        "case_id": "synthetic",
        "title": "솔빛교통 감면 제도",
        "version": "1",
        "body": "솔빛교통 감면 제도를 안내했다. 감면 정책을 설명했다. 솔빛교통 감면 대상 기간은 올해부터 내년까지다.",
        "local_inference": True,
        "quotation": False,
    }
    entries = [dict(article=article, first=[first], target=3) for first in (1, 2)]
    source, out = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    source.write_text(
        "".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8"
    )
    monkeypatch.setattr(
        "sys.argv", ["date_role_audit", "--input", str(source), "--out", str(out)]
    )
    main()
    output = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert out.stat().st_mode & 0o777 == 0o600
    for given, row in zip(entries, output, strict=True):
        assert row["article_hash"] == digest(article)
        assert row["input_hash"] == digest(given)
        assert row["first"] == given["first"]
        assert row["target"] == given["target"]
    assert output[0]["input_hash"] != output[1]["input_hash"]
