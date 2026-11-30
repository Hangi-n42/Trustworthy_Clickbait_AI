"""Development check for Korean earnings headlines with an amount and a YoY change.

Only the selected sentences can supply values. An adjacent earnings disclosure may
supply their omitted issuer. Unsupported grammar or ambiguous scope stays on hold.
"""

import re
from decimal import Decimal

from .core import sentences, validate_article, validate_candidate

VERSION = "kr-earnings-citation-1"
# An intentionally narrow grammar for statements of realized earnings.
ISSUER = r"[가-힣A-Za-z0-9]{1,30}(?:전자|전기|제약|은행|화학|산업|금융|통신|물산|건설|증권|보험|전력|바이오|테크|상사)"
YEAR = r"(?:지난해|작년|올해|금년|[12][0-9]{3}년)"
QUARTER = r"[1-4]분기"
METRIC = r"(?:영업이익|영업익|매출액|매출|순이익)"
NUM = r"(?:[0-9]{1,3}(?:,[0-9]{3}){1,3}|[0-9]{1,12})(?:\.[0-9]{1,4})?"
MONEY = rf"(?:{NUM}\s*조(?:\s*{NUM}\s*억)?\s*원?|{NUM}\s*억\s*원?|{NUM}\s*원)"
YOY = r"전년\s*(?:동기\s*)?(?:대비|比)"
DIRECTION = r"(?:증가|감소|상승|하락|↑|↓)"
HEAD = re.compile(
    rf"(?P<company>{ISSUER})\s*,\s*(?P<year>{YEAR})\s*(?P<period>연간|{QUARTER})?\s*"
    rf"(?P<metric>{METRIC})\s*(?P<amount>{MONEY})\s*(?:…+|\.{{3}}|,)\s*"
    rf"{YOY}\s*(?P<rate>{NUM})\s*%\s*(?P<direction>{DIRECTION})"
)
DISCLOSURE = re.compile(
    rf"(?:(?P<company>{ISSUER})(?:은|는|이|가)\s+)?(?P<year>{YEAR})\s*"
    rf"(?P<period>연간|{QUARTER})(?:으로는|으로|에는|에|은|는)?\s+"
    rf"(?:[12][0-9]{{3}}년 이후 (?:최대|최소)인\s+)?(?P<items>.+?)(?:을|를)\s*"
    r"기록(?:했다|했다고\s*(?:[0-9]{1,2}일\s*)?(?:공시했다|밝혔다))\s*[.]?"
)
AMOUNT_PAIR = re.compile(rf"(?P<metric>{METRIC})\s*(?P<value>{MONEY})")
REVERSE_AMOUNT = re.compile(rf"(?P<value>{MONEY})\s*(?P<metric>{METRIC})")
RATES = re.compile(rf"{YOY}\s+(?P<items>.+?)(?:한 수치다|했다|했다는 수치다)\s*[.]?")
RATE_PAIR = re.compile(
    rf"(?P<metric>{METRIC})(?:은|는|이|가)?\s*(?:무려\s*)?(?P<value>{NUM})\s*%\s*"
    rf"(?P<direction>증가|감소|상승|하락)?"
)
# Only a continuation made entirely of metric outcomes may bridge an omitted issuer.
METRIC_OUTCOME = (
    rf"{METRIC}(?:은|는)\s*(?:{YOY}\s*)?(?:"
    rf"{NUM}\s*%\s*(?:늘고|줄고|늘었다|줄었다|증가했고|감소했고|증가했다|감소했다)"
    r"|(?:흑자|적자)\s*전환(?:했고|했다))"
)
BRIDGE = re.compile(rf"{METRIC_OUTCOME}(?:,\s*{METRIC_OUTCOME})*\s*[.]?")


def metric_name(value):
    return {"영업익": "영업이익", "매출액": "매출"}.get(value, value)


def period_key(year, period):
    year = {"지난해": "전년", "작년": "전년", "금년": "올해"}.get(year, year)
    return year + " " + (period or "연간")


def direction_key(word):
    return "증가" if word in ("증가", "상승", "↑") else "감소"


def number(value):
    return Decimal(value.replace(",", ""))


def won(value):
    scale = {"조": 10**12, "억": 10**8, "원": 1}
    total = sum(
        number(n) * scale[u] for n, u in re.findall(rf"({NUM})\s*(조|억|원)", value)
    )
    return format(total.normalize(), "f")


def parse_disclosure(text):
    report = DISCLOSURE.fullmatch(text)
    if not report:
        return None
    metrics = {}
    for item in re.split(rf"\s*(?:과|와|및)\s*|,\s+|,(?={METRIC})", report["items"]):
        pair = AMOUNT_PAIR.fullmatch(item) or REVERSE_AMOUNT.fullmatch(item)
        if not pair or metric_name(pair["metric"]) in metrics:
            return None
        metrics[metric_name(pair["metric"])] = won(pair["value"])
    return report, metrics


def source_rate(text, wanted):
    report = RATES.fullmatch(text)
    if not report:
        return None
    metrics = {}
    # A comma followed by whitespace or the next metric separates fields.
    for item in re.split(rf",\s*(?={METRIC})", report["items"]):
        pair = RATE_PAIR.fullmatch(item.strip())
        if not pair or metric_name(pair["metric"]) in metrics:
            return None
        metrics[metric_name(pair["metric"])] = pair
    pair = metrics.get(wanted)
    if pair is None or not pair["direction"]:
        return None
    return format(number(pair["value"]).normalize(), "f"), direction_key(
        pair["direction"]
    )


def issuer_context(rows, amount_id, report):
    if report["company"]:
        return report["company"], amount_id
    preceding = rows[max(0, amount_id - 3) : amount_id - 1]
    for row in reversed(preceding):
        previous = parse_disclosure(row["text"])
        if previous and previous[0]["company"]:
            return previous[0]["company"], row["id"]
        if not BRIDGE.fullmatch(row["text"]):
            break
    return None


def check_financial_citation(article, candidate):
    """Return an auditable citation decision without granting publication rights."""
    validate_article(article)
    result = {"version": VERSION, "decision": "hold", "reason": None, "fields": {}}

    def hold(reason):
        return dict(result, reason=reason)

    if not article["local_inference"]:
        return hold("local_rights_missing")
    try:
        quotes = validate_candidate(article, candidate)
    except ValueError as exc:
        return hold(str(exc))
    head = HEAD.fullmatch(candidate["claim"].strip())
    if not head:
        return hold("unsupported_title")
    if candidate["counter"] or len(quotes) != 2:
        return hold("needs_two_support_sentences")
    amount, change = sorted(quotes, key=lambda q: q["id"])
    if change["id"] != amount["id"] + 1:
        return hold("evidence_scope_unclear")
    disclosure = parse_disclosure(amount["text"])
    if not disclosure:
        return hold("amount_scope_unclear")
    report, amounts = disclosure
    metric = metric_name(head["metric"])
    if metric not in amounts:
        return hold("metric_missing_from_amount")
    rate = source_rate(change["text"], metric)
    if rate is None:
        return hold("metric_change_unconfirmed")
    issuer = issuer_context(sentences(article["body"]), amount["id"], report)
    if not issuer:
        return hold("issuer_scope_unclear")
    fields = {
        "company": (head["company"], issuer[0], [issuer[1]]),
        "period": (
            period_key(head["year"], head["period"]),
            period_key(report["year"], report["period"]),
            [amount["id"]],
        ),
        "metric": (metric, metric, [amount["id"], change["id"]]),
        "amount_won": (won(head["amount"]), amounts[metric], [amount["id"]]),
        "yoy_rate_pct": (
            format(number(head["rate"]).normalize(), "f"),
            rate[0],
            [change["id"]],
        ),
        "direction": (direction_key(head["direction"]), rate[1], [change["id"]]),
    }
    result["fields"] = {
        key: {"title": lhs, "evidence": rhs, "sentence_ids": ids, "match": lhs == rhs}
        for key, (lhs, rhs, ids) in fields.items()
    }
    mismatches = [key for key, (lhs, rhs, _) in fields.items() if lhs != rhs]
    result.update(
        decision="hold" if mismatches else "pass",
        reason="field_mismatch" if mismatches else "all_fields_match",
        mismatches=mismatches,
    )
    return result
