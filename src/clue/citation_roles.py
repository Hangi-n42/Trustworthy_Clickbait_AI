"""Conservative checks on a verified sentence's role in a reader explanation."""

import re

from .citation_witness import ENDING, SUBJECT, TOKEN, measures

UNCERTAIN = re.compile(
    r"(?:전망|예상|추정)(?:했|한|하|치|이다|된다|을|이|(?=$|[\s.]))|가능성|예정|(?:할|될|한다는|하겠다는)\s*계획|계획(?:이다|\s*단계)|검토\s*(?:중|단계)|목표(?:로|치)|전망치|예상치|할 것으로|될 것으로"
)
DENIAL = re.compile(
    r"않|아니|아닌|못했|못하|없|부인|취소|철회|무산|반려|미확정|미정|사실무근|오보|불발|제외"
)
RESTRICTION = re.compile(r"에게만|에만|에서만|한해서|한하여|경우에만|때만|한정")
UNIVERSAL = re.compile(r"모든|누구나|전원|전체|예외 없이")
OPPOSITES = (
    ("상승|증가|올랐|인상|확대", "하락|감소|내렸|인하|축소"),
    ("면제", "부과|징수"),
    ("승인|허가", "거부|반려"),
    ("시작|개시", "종료|중단"),
)
# Relative dates cannot be resolved to absolute dates without an anchored publication date.
PERIOD_WORDS = {
    "올해": "올해",
    "금년": "올해",
    "지난해": "지난해",
    "작년": "지난해",
    "전년": "지난해",
    "내년": "내년",
    "재작년": "재작년",
    "금월": "이달",
    "이달": "이달",
    "이번달": "이달",
    "지난달": "지난달",
    "전월": "지난달",
    "다음달": "내달",
    "내달": "내달",
    "이번분기": "이번분기",
    "지난분기": "지난분기",
    "다음분기": "다음분기",
    "상반기": "상반기",
    "하반기": "하반기",
    "오늘": "오늘",
    "어제": "어제",
    "내일": "내일",
}
PERIOD_TOKEN = re.compile(
    r"(?<![0-9])(?:(?:19|20)\d{2}\s*년|(?:1[0-2]|0?[1-9])\s*월|(?:3[01]|[12]\d|0?[1-9])\s*일|[1-4]\s*분기)"
    r"|(?:이번|지난|다음)\s*(?:달|분기)|올해|금년|지난해|작년|전년|내년|재작년|금월|이달|전월|내달|상반기|하반기|오늘|어제|내일"
)
CLAUSE_BREAK = re.compile(r"[,;…]|지만\s+|(?:했고|하고|했고도|했고서|했으며|했으나|했는데|반면)\s+")


def event_periods(text):
    values = {m[0].replace(" ", "") for m in PERIOD_TOKEN.finditer(text)}
    return {PERIOD_WORDS.get(t, t.lstrip("0")) for t in values}


def event_actors(text):
    actors = set()
    for clause in CLAUSE_BREAK.split(text):
        clause = clause.lstrip()
        # An explicit leading date is an adverb in “지난해 한빛은 …”.
        while match := PERIOD_TOKEN.match(clause):
            clause = re.sub(
                r"^(?:에는|에도|에|은|는|도)?\s*", "", clause[match.end() :]
            )
        subject = SUBJECT.match(clause)
        if subject:
            actors.add(subject[1])
    return actors


OBJECT = re.compile(
    r"(?<![가-힣A-Za-z0-9])([가-힣A-Za-z0-9]{2,}?)(?:을|를)(?=\s|[,.!?]|$)"
)
ANAPHOR = re.compile(
    r"(?:해당|그|이)\s*(?:거래|사안|사건|안건|조치|계획|사항)(?:을|를|에|은|는)"
)


def unrelated_denial(claim, quote):
    """A denial about a different explicit object does not refute an affirmed event."""
    if bool(DENIAL.search(claim)) == bool(DENIAL.search(quote)):
        return False
    denial, affirmation = (claim, quote) if DENIAL.search(claim) else (quote, claim)
    targets = set(OBJECT.findall(affirmation))
    if not targets:
        return False
    clauses = [c for c in CLAUSE_BREAK.split(denial) if DENIAL.search(c)]
    return bool(clauses) and all(
        OBJECT.search(c)
        and targets.isdisjoint(OBJECT.findall(c))
        and not ANAPHOR.search(c)
        for c in clauses
    )


def event_terms(text):
    subject = SUBJECT.match(text)
    tail = text[subject.end() :] if subject else text
    words = {
        re.sub(r"(?:하지|되지)$", "", ENDING.sub("", w)) for w in TOKEN.findall(tail)
    }
    return {
        w
        for w in words
        if len(w) >= 2 and w not in {"회사", "기업", "모든", "전체", "밝혔다", "않았다"}
    }


def role_gap(claim, quote, kind):
    """A strong NLI score alone cannot turn silence into a rebuttal or a forecast into a fact."""
    if kind == "support":
        if UNCERTAIN.search(quote) and not UNCERTAIN.search(claim):
            return "forecast_or_plan_used_as_fact"
        return None
    actors, witnesses = event_actors(claim), event_actors(quote)
    if actors and witnesses and (actors != witnesses or len(actors) != 1):
        return "counter_actor_unconfirmed"
    if event_periods(claim) != event_periods(quote):
        return "counter_period_unconfirmed"
    if unrelated_denial(claim, quote):
        return "counter_object_unconfirmed"
    if not event_terms(claim) & event_terms(quote):
        return "counter_event_unconfirmed"
    if bool(DENIAL.search(quote)) != bool(DENIAL.search(claim)):
        return None
    if UNIVERSAL.search(claim) and RESTRICTION.search(quote):
        return None
    if any(
        (re.search(up, claim) and re.search(down, quote))
        or (re.search(down, claim) and re.search(up, quote))
        for up, down in OPPOSITES
    ):
        return None
    # Only compare values bound to a shared named metric. Merely seeing another number
    # in the article does not give that number a contradictory role.
    _, _, desired = measures(claim)
    _, _, actual = measures(quote)
    for metric in desired.keys() & actual.keys():
        if desired[metric].isdisjoint(actual[metric]) and {
            unit for _, unit in desired[metric]
        } == {unit for _, unit in actual[metric]}:
            return None
    return "explicit_counter_relation_missing"


def checked_role(claim, quote, kind, scores, *, combined=False):
    """Use the bound forward NLI record; structured and joint evidence keep their own proof."""
    from .citation_witness import rate_witness

    gap = role_gap(claim, quote, kind)
    if (
        gap in {"counter_event_unconfirmed", "explicit_counter_relation_missing"}
        and scores
    ):
        if all(p["contradiction"] >= 0.90 for p in scores.values()):
            return None
    if gap:
        return gap
    if kind == "support" and scores and not combined and not rate_witness(claim, quote):
        if all(
            p["entailment"] <= max(p["neutral"], p["contradiction"])
            for p in (scores["ko"], scores["cross"])
        ):
            return "independent_support_unconfirmed"
    return None
