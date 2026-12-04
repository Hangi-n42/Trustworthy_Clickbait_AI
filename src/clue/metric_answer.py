"""Resolve a trailing amount question from an explicitly attributed reported result."""
import re

from .citation_witness import MEASURE, METRIC, NUM, measures

QUESTION = re.compile(r"(?:과연\s*)?얼마(?:나)?(?:\s*(?:되길래|될까|일까|인가|였나|였을까|일지))?\s*[?？]")
NAME = r"[가-힣A-Za-z][가-힣A-Za-z0-9&]{1,29}?"
PARTICLE = r"(?:은|는|이|가)"
OFFICER = r"(?:대표이사|대표|사장|회장|대표이사 사장)\s+[가-힣]{2,5}"
SUBJECT_NOTE = re.compile(rf"^({NAME})\s*(?:\({OFFICER}\)|（{OFFICER}）)({PARTICLE})(?=\s)")
TIME = r"(?:올해|금년|지난해|작년|이번\s*분기|전년|올\s*상반기|올\s*하반기|\d{4}년(?:\s*[1-4]분기)?)"
RECORD = r"(?:역대|사상)\s*(?:최대|최고)(?:\s*규모(?:의|인)?)?"
NUMBER = rf"(?=\d)(?:{NUM}\s*(?:조|억|만)\s*)*(?:{NUM}\s*)?(?:원|달러|유로|엔|위안)"
MET = METRIC.pattern
FACT = re.compile(
    rf"(?P<actor>{NAME})(?:{PARTICLE})?\s+(?:(?P<period>{TIME})\s+)?"
    rf"(?:(?P<record>{RECORD})\s+)?(?P<metric>{MET})(?:은|는|이|가|을|를)?\s*"
    rf"(?:(?P<value>{NUMBER})(?:을|를)?\s*)?(?:달성|기록)(?:했다|하였다)?[.!]?"
)
# Only realised amounts in one subject's affirmative report are eligible. A second
# metric may precede or follow the requested one, but cannot supply its value.
HEADER = re.compile(rf"^(?P<actor>{NAME}){PARTICLE}\s+(?:창립\s*\d+주년을\s*맞은\s+)?"
                    rf"(?:(?P<period>{TIME})\s+)?(?:(?P<record>{RECORD})\s+)?")
ITEM = re.compile(rf"(?:(?P<m>{MET})(?:은|는|이|가)?\s*(?P<v>{NUMBER})|"
                  rf"(?P<rv>{NUMBER})(?:의)?\s*(?P<rm>{MET}))(?:을|를)?\s*")
VERB = re.compile(r"(?:달성|기록)(?:했다고|하고|했고|했다|하였다)|올렸(?:다고|고|다)")
END = re.compile(r"(?:\s*(?:\d{1,2}일\s+)?(?:밝혔다|발표했다|공시했다))?[.!]?")

def issuer_text(text):
    return SUBJECT_NOTE.sub(r"\1\2", text, count=1)

def _metric(text):
    return "매출" if text in ("매출액", "매출") else text

def reported_answer(claim, quote):
    """Return the source span only when the complete proposition and value agree."""
    fact = FACT.fullmatch(claim.strip())
    normalized = issuer_text(quote)
    head = HEADER.match(normalized)
    if not fact or not head or fact["actor"] != head["actor"]:
        return None
    periods = {"금년": "올해", "작년": "지난해"}
    if fact["period"] and periods.get(fact["period"], fact["period"]) != periods.get(head["period"], head["period"]):
        return None
    if fact["record"] and not head["record"]:
        return None
    pos = head.end()
    answers = []
    while item := ITEM.match(normalized, pos):
        verb = VERB.match(normalized, item.end())
        if not verb:
            return None
        metric = item["m"] or item["rm"]
        field = "v" if item["v"] is not None else "rv"
        value = item[field]
        numbers = measures(value)[1]
        if len(numbers) != 1 or not MEASURE.fullmatch(value.strip()):
            return None
        if _metric(metric) == _metric(fact["metric"]):
            if fact["record"] and pos != head.end():
                # A record modifier on the first metric cannot qualify a later one.
                return None
            offset = len(quote) - len(normalized)
            answers.append(dict(metric=metric, value=value, start=item.start(field)+offset,
                                end=item.end(field)+offset))
        pos = verb.end()
        if normalized[pos-1:pos] != "고" or verb[0].endswith("다고"):
            if not END.fullmatch(normalized[pos:]) or (verb[0].endswith("다고") and not normalized[pos:].strip(".! ")):
                return None
            break
        pos += len(normalized[pos:]) - len(normalized[pos:].lstrip())
    else:
        return None
    if len(answers) != 1:
        return None
    answer = answers[0]
    if fact["value"] and measures(fact["value"])[1].keys() != measures(answer["value"])[1].keys():
        return None
    return answer


def mentions_metric_amount(claim, quote):
    """Conservative veto only: a competing amount may not disappear during recovery."""
    fact = FACT.fullmatch(claim.strip())
    if not fact or not any(
        _metric(match[0]) == _metric(fact["metric"]) for match in METRIC.finditer(quote)
    ):
        return False
    other_spans = set()
    for pair in ITEM.finditer(quote):
        if _metric(pair["m"] or pair["rm"]) == _metric(fact["metric"]):
            return True
        other_spans.add(pair.span("v" if pair["v"] is not None else "rv"))
    # An unassigned amount is ambiguous; values explicitly attached to another
    # metric do not compete for this one.
    return any(match.span() not in other_spans for match in MEASURE.finditer(quote))
