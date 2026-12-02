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
GENERIC_SUBJECT = {"회사", "당사", "기관", "은행", "그", "이사회", "정부"}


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
    actor, witness = SUBJECT.match(claim), SUBJECT.match(quote)
    if (
        actor
        and witness
        and actor[1] != witness[1]
        and actor[1] not in quote
        and witness[1] not in GENERIC_SUBJECT
    ):
        return "counter_actor_unconfirmed"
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
