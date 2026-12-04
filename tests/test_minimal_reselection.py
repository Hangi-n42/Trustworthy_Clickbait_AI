import pytest

from clue.citation import fixed_record, inspect_record
from clue.demo import fixture
from clue.selection import choose_evidence

TITLE = "중앙도서관 독서교실 개설…대상은 청소년"
FIRST = "중앙도서관은 청소년 대상 독서교실을 개설했다."
MORE = "독서교실의 대상은 청소년이다."


def votes(label):
    return {
        k: {
            s: 0.98 if s == label else 0.01
            for s in ("entailment", "neutral", "contradiction")
        }
        for k in ("ko", "cross", "baseline")
    }


def sample(other=MORE, ids=(1, 2)):
    a, _ = fixture("reading")
    a.update(title=TITLE, body=FIRST + "\n" + other)
    return a, dict(claim=TITLE, support=list(ids), counter=[], reason="context")


def relation(p, h):
    if ". " in p or (p != FIRST and h in (TITLE, "중앙도서관 독서교실 개설")):
        return votes("neutral")
    return votes("entailment")


def test_joint_hold_checks_only_an_original_singleton_and_keeps_audit():
    a, c = sample()
    assert (
        inspect_record(a, c, fixed_record(a, c, relation))["reason"]
        == "joint_scope_unconfirmed"
    )
    chosen, rec, log = choose_evidence(a, c, relation)
    assert chosen["support"] == [1] and log["original"] == c
    assert (
        log["method"] == "minimal_original"
        and log["removed"] == [2]
        and log["added"] == []
    )
    assert len(log["subset_checks"]) == 1 and log["subset_checks"][0]["seconds"] >= 0
    assert log["removed_checks"][0]["sentence"] == 2
    assert inspect_record(a, chosen, rec)["reason"] is None


@pytest.mark.parametrize(
    "other",
    [
        "단, 기존 회원에게만 해당한다.",
        "등록 회원만 참여할 수 있다.",
        "보호자가 동의해야 독서교실에 들어갈 수 있다.",
        "독서교실 접수 대상은 부산 거주 청소년으로 국한된다.",
        "신청서에 보호자 동의를 첨부하면 독서교실에 참여할 수 있다.",
        "독서교실의 대상은 대학생이다.",
        "독서교실의 대상은 부산 청소년이다.",
        "학생은 사전 등록해야 한다.",
        "교육청은 독서교실을 안 열었다.",
        "다만 독서교실은 시범 운영이다.",
        "개설했다는 발표는 사실이 아니다.",
        "이 계획을 교육청이 철회했다.",
        "청소년 한 명에게 최대 두 번 허용된다.",
        "내년 상반기로 운영 시기가 바뀐다.",
    ],
)
def test_scope_or_disagreement_in_removed_sentence_stays_held(other):
    a, c = sample(other)
    chosen, r, log = choose_evidence(a, c, relation)
    assert chosen == c and log["status"] == "held"
    assert inspect_record(a, c, r)["reason"]
    assert log["removed_checks"][0]["reason"] == "removed_scope_or_exception"


def test_individual_link_coverage_does_not_replace_whole_title_check_or_counter():
    a, c = sample()

    def whole_unknown(p, h):
        return votes("neutral") if h == TITLE else relation(p, h)

    chosen, r, log = choose_evidence(a, c, whole_unknown)
    assert (
        chosen == c and log["subset_checks"][0]["reason"] == "single_title_unconfirmed"
    )

    def disputed(p, h):
        return votes("contradiction") if h == TITLE and p == MORE else relation(p, h)

    assert (
        choose_evidence(a, c, disputed)[2]["removed_checks"][0]["reason"]
        == "removed_counter_indication"
    )

    def explicit_counter(p, h):
        return votes("contradiction") if p == MORE else votes("entailment")

    counter = dict(c, support=[1], counter=[2])
    kept, rec, log = choose_evidence(a, counter, explicit_counter)
    assert (
        kept == counter
        and log["status"] == "original"
        and inspect_record(a, kept, rec)["reason"] is None
    )
    assert choose_evidence(a, counter, relation)[2]["status"] == "held"


@pytest.mark.parametrize("ids", [[1, 1], [1, 3], [], [2]])
def test_invalid_or_missing_evidence_cannot_become_an_approval(ids):
    a, c = sample("지역 축제가 열렸다.", ids)
    a["body"] = "기온이 높았다.\n지역 축제가 열렸다."
    _, _, log = choose_evidence(a, c, lambda *_: votes("neutral"))
    assert log["status"] == "held" and "subset_checks" not in log


@pytest.mark.parametrize(
    "headline,text,safe",
    [
        ("지역 증시 상승", "해빛 주가가 거래량 증가로 4% 이상 상승했다.", True),
        ("해빛 주가 상승", "해빛 주가가 거래량 증가로 4% 이상 상승했다.", False),
        ("지역 증시 상승", "시장지수가 4% 이상 상승했다.", False),
        ("지역 증시 상승", "해빛 주가가 4% 이상 상승하면 지수가 오른다.", False),
    ],
)
def test_qualifier_on_a_different_named_field(headline, text, safe):
    from clue.selection import safe_removal

    a, _ = fixture("sector")
    a["title"] = headline
    pool = [dict(text=headline + "했다."), dict(text=text)]
    assert (
        safe_removal(
            a,
            dict(support=[1, 2]),
            [1],
            pool,
            lambda *_: votes("neutral"),
            {"original_reason": "unjustified_quote"},
        )
        is safe
    )


def test_minimal_candidate_still_needs_a_fresh_human_review(tmp_path):
    from clue.citation import V7_1_R9
    from clue.core import digest
    from clue.operations import Runtime
    from clue.policy import initial_crt, signals
    from clue.selection import SELECTION_VERSION

    a, c = sample()
    chosen, record, log = choose_evidence(a, c, relation, version=V7_1_R9)
    _, result = fixture("reading")
    fp = V7_1_R9 + ":" + digest(["fixture", SELECTION_VERSION])
    result.update(
        article_hash=digest(a),
        candidate=chosen,
        citation_record=record,
        selection=log,
        fingerprint=fp,
    )
    crt = initial_crt()
    crt.update(
        id="minimal",
        fingerprint=V7_1_R9 + ":older-selection",
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    assert "TRG-11" in signals(result, crt)["flags"]
    crt["fingerprint"] = fp
    ops = tmp_path / "ops"
    rt = Runtime.create(ops, True, lambda: 1000.0)
    lead, tech, primary = [
        (ops / (k + ".key")).read_text() for k in ("lead", "tech", "primary")
    ]
    rt.configure(lead, crt, 1)
    rt.submit(tech, a, result)
    assert rt.reader("reading")["state"] != "preview"
    h = rt.blind(primary, "reading")["hash"]
    rt.review(primary, "reading", h, "lock", "preview", "test source")
    rt.review(primary, "reading", h, "reveal")
    rt.review(primary, "reading", h, "decide", "preview", "reviewed retained witness")
    assert rt.reader("reading")["state"] == "preview"
    rt.close()


def test_participants_attached_to_another_event_are_not_redundant():
    a, c = sample()
    wrong = "중앙도서관은 독서교실을 개설했고 청소년 대상 전시회를 열었다."
    a["body"] = wrong + "\n" + MORE

    def mistaken(p, h):
        return relation(FIRST if p == wrong else p, h)

    chosen, _, log = choose_evidence(a, c, mistaken)
    assert chosen == c and log["status"] == "held"
    assert log["removed_checks"][0]["basis"] == "eligibility_not_repeated"
