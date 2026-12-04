"""Additional evidence witnesses for the opt-in r12 verifier."""
from .citation_witness import measures
from .metric_answer import HEADER, issuer_text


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
