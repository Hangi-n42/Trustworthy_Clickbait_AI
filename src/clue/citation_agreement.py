"""Additional evidence witnesses for the opt-in r12 verifier."""
import re

from .citation_witness import measures
from .metric_answer import HEADER, TIME, issuer_text


def corroborated_amount(answers, quotes):
    """All entries were individually bound to the preceding fact by reported_answer."""
    by_id = {q["id"]: q["text"] for q in quotes}
    keys = set()
    for answer in answers:
        head = HEADER.match(issuer_text(by_id[answer["sentence"]]))
        if not head or not head["period"]:
            return False
        period = "".join(head["period"].split())
        period = {"금년": "올해", "작년": "지난해"}.get(period, period)
        metric = "매출" if answer["metric"] == "매출액" else answer["metric"]
        amount, currency = next(iter(measures(answer["value"])[1]))
        keys.add((head["actor"], period, metric, amount, currency))
    return len(keys) == 1


# Exact affirmative/negative financial actions. A statement of non-confirmation
# does not refute a proposal, and silence about an event cannot fill this frame.
_ACTION = r"승인|확정|집행|의결|체결|발행|인수|매각|공시|상환|철회|추진|신청"
_EVENT = re.compile(
    rf"(?:(?P<before>{TIME})\s+)?"
    rf"(?P<actor>[가-힣A-Za-z][가-힣A-Za-z0-9&]{{1,29}}?)(?:은|는|이|가)\s+"
    rf"(?:(?P<after>{TIME})\s+)?"
    rf"(?P<object>[가-힣A-Za-z0-9]{{2,30}}?)(?:을|를)\s+"
    rf"(?P<short>안\s+)?(?P<action>{_ACTION})(?P<form>했다|하였다|한다|하지\s+않았다|하지\s+않는다)"
    rf"(?P<report>고\s+밝혔다)?"
)


def _event(text, *, source):
    match = _EVENT.fullmatch(issuer_text(text.rstrip().rstrip(".。．!！").rstrip()))
    if not match or (match["before"] and match["after"]) or (not source and match["report"]):
        return None
    form = match["form"]
    if match["short"] and form.startswith("하지"):
        return None
    period = "".join((match["before"] or match["after"] or "").split())
    period = {"금년": "올해", "작년": "지난해"}.get(period, period)
    return (
        match["actor"], period, match["object"], match["action"],
        form.endswith(("했다", "였다", "았다")),
    ), bool(match["short"] or form.startswith("하지"))


def counter_gap(claim, quote):
    if re.search(r"[?？]", quote) or re.search(r"[?？]", claim):
        return "counter_question_not_asserted"
    headline, source = _event(claim, source=False), _event(quote, source=True)
    if headline and source and headline[0] != source[0]:
        return "counter_event_mismatch"
    return None


def direct_counter(claim, quote, scores):
    headline, source = _event(claim, source=False), _event(quote, source=True)
    if not headline or not source or not headline[0][1] or headline[0] != source[0] or headline[1] == source[1]:
        return False
    return (
        any(scores[k]["contradiction"] > max(scores[k]["neutral"], scores[k]["entailment"])
            for k in ("ko", "cross"))
        and all(s["entailment"] < .90 for s in scores.values())
    )
