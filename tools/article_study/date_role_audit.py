"""Compare plain date markers with source-bound date roles for private review."""

import argparse
import os
import re

from clue.citation_scope import PARAGRAPH_BREAK, event_link
from clue.core import canonical, digest, rows, sentences, validate_article

YEAR = r"(?:(?:19|20)\d{2}|['‘’]\s*\d{2})\s*년"
MONTH = r"(?:0?[1-9]|1[0-2])\s*월"
DAY = r"(?:0?[1-9]|[12]\d|3[01])\s*일(?!\s*(?:간|동안|씩))"
RELATIVE = r"올해|내년|지난해|작년|이달|내달|지난달|오늘|내일|어제"
BOUNDARY = r"(?<!\w)"
RELATIVE_END = r"(?=(?:\s*(?:초|말))?(?:부터|까지|이전|이후)?(?:의|에|은|는|이|가|도|를|을|으로|로)?(?:\W|$))"
CALENDAR_DATE = (
    rf"{YEAR}(?:\s*{MONTH}(?:\s*{DAY})?)?|"
    rf"(?:올해|내년|지난해|작년)\s*{MONTH}(?:\s*{DAY})?|"
    rf"{MONTH}(?:\s*{DAY})?|{DAY}"
)
DOTTED_MONTH = rf"(?:(?:19|20)\d{{2}}|['‘’]\s*\d{{2}})\s*\.\s*{MONTH}(?:\s*{DAY})?"
DATE = re.compile(
    rf"{BOUNDARY}(?:{DOTTED_MONTH}|{CALENDAR_DATE}|(?:{RELATIVE}){RELATIVE_END})"
)
ENDPOINT = rf"(?:{DOTTED_MONTH}|{CALENDAR_DATE}|{RELATIVE})(?:\s*(?:초|말))?"
DATE_PERIOD = re.compile(
    rf"{BOUNDARY}(?P<start>{ENDPOINT})\s*(?:(?P<from>부터)|[~∼–-])\s*"
    rf"(?P<end>{ENDPOINT})(?(from)\s*까지|(?:\s*까지)?)"
)
CLAUSE = re.compile(r"[,;]|(?:했고|했으며|했지만|하고|하였고|하되)\s+")
DATE_LIST_JOIN = re.compile(r"\s*(?:와|과|및|또는)\s*")
EFFECT = re.compile(r"시행|적용|발효|개시")
BACKGROUND = re.compile(r"발표|공개|예고|보도|(?:업무\s*)?협약|계약\s*체결|협의")
REPORT = re.compile(r"밝혔|전했|설명했|말했")
UNRESOLVED = re.compile(
    r"(?:시행|적용)(?:안|\s*(?:방안|여부|검토))|(?:시행일|적용일).{0,12}(?:검토|미정)"
)
CUTOFF = re.compile(r"^\s*(?:말|초)?\s*(?:까지|이전|이후|기준|이내)")
ELIGIBILITY = re.compile(r"대상|자격|요건|한정|신청|등록|만\s*해당")
ELIGIBILITY_PERIOD = re.compile(
    r"(?:대상|자격|인정)\s*(?:연체\s*(?:발생\s*)?)?기간|적용\s*대상\s*기간"
)
SCHEDULED = re.compile(r"예정|계획|방침|전제|경우|내년|내달|내일|시행할|적용할")
NEGATED = re.compile(r"(?:시행|적용)\s*(?:하지|되지)\s*않|미정|미확정|철회|취소")
LINKED = {"shared_event_terms", "explicit_local_reference"}
REVIEW_ROLES = {"effective_start", "eligibility_cutoff", "eligibility_period"}


def _role(text, date, left, right):
    window = text[left:right]
    after = text[date.end() : right]
    cutoff = CUTOFF.match(after)
    if cutoff and ELIGIBILITY.search(window):
        return "eligibility_cutoff", "stated", (date.end(), date.end() + cutoff.end())

    effect = EFFECT.search(after)
    background = BACKGROUND.search(after)
    if (
        effect
        and not background
        and not (NEGATED.search(window) or UNRESOLVED.search(window))
    ):
        state = "scheduled" if SCHEDULED.search(window) else "stated"
        return (
            "effective_start",
            state,
            (date.end() + effect.start(), date.end() + effect.end()),
        )
    if not effect and (background := background or REPORT.search(after)):
        return (
            "background",
            "stated",
            (date.end() + background.start(), date.end() + background.end()),
        )
    return "unknown", "unconfirmed", None


def _period_role(text, left, right):
    # Only pair explicit endpoints. A date range alone says nothing about who qualifies.
    window = text[left:right]
    cue = ELIGIBILITY_PERIOD.search(window)
    if cue and not NEGATED.search(window):
        state = "scheduled" if SCHEDULED.search(window) else "stated"
        return "eligibility_period", state, (left + cue.start(), left + cue.end())
    if BACKGROUND.search(window):
        return "background", "stated", None
    return "unknown", "unconfirmed", None


def compare(article, first, target):
    validate_article(article)
    if not article["local_inference"]:
        raise ValueError("local_rights_missing")
    pool = sentences(article["body"])
    if (
        not isinstance(first, list)
        or not first
        or any(type(n) is not int or not 1 <= n <= len(pool) for n in first)
        or len(first) != len(set(first))
        or type(target) is not int
        or not 1 <= target <= len(pool)
        or target in first
    ):
        raise ValueError("invalid_date_audit_sentence_ids")

    ordinary = []
    roles = []
    for n in range(max(1, target - 1), min(len(pool), target + 1) + 1):
        if n in first:
            continue
        sentence = pool[n - 1]
        if n != target:
            lo, hi = sorted((n, target))
            gap = article["body"][pool[lo - 1]["end"] : pool[hi - 1]["start"]]
            if PARAGRAPH_BREAK.search(gap):
                continue

        text = sentence["text"]
        dates = list(DATE.finditer(text))
        periods = list(DATE_PERIOD.finditer(text))
        cuts = [0, *(m.end() for m in CLAUSE.finditer(text)), len(text)]
        absolute = sentence["start"]
        source = ("before", "target", "after")[n - target + 1]
        ordinary.extend(
            {
                "sentence": n,
                "source": source,
                "date_span": [absolute + date.start(), absolute + date.end()],
            }
            for date in dates
        )
        temporal_units = [(period, True) for period in periods]
        temporal_units.extend(
            (date, False)
            for date in dates
            if not any(
                period.start() < date.end() and date.start() < period.end()
                for period in periods
            )
        )
        temporal_units.sort(key=lambda unit: unit[0].start())
        for i, (date, is_period) in enumerate(temporal_units):
            mark = {
                "sentence": n,
                "source": source,
                "date_span": [absolute + date.start(), absolute + date.end()],
            }
            clause_left = max((x for x in cuts if x <= date.start()), default=0)
            right = min((x for x in cuts if x > date.end()), default=len(text))
            if i + 1 < len(temporal_units):
                right = min(right, temporal_units[i + 1][0].start())
            left = clause_left
            if i:
                prev, prev_is_period = temporal_units[i - 1]
                # A simple list of dates can share the clause's subject. With
                # a predicate between dates, use only the local date segment.
                joined = (
                    not is_period
                    and not prev_is_period
                    and prev.start() >= clause_left
                    and DATE_LIST_JOIN.fullmatch(text[prev.end() : date.start()])
                )
                if not joined:
                    left = max(left, prev.end())
            if is_period:
                mark["period_start_span"] = [absolute + x for x in date.span("start")]
                mark["period_end_span"] = [absolute + x for x in date.span("end")]
                role, state, evidence = _period_role(text, left, right)
            else:
                role, state, evidence = _role(text, date, left, right)
            # An action in another clause cannot bind a date to the title.
            local = {
                **sentence,
                "text": text[left:right],
                "start": sentence["start"] + left,
                "end": sentence["start"] + right,
            }
            links = [
                event_link(article["body"], pool, article["title"], pool[p - 1], local)[
                    0
                ]
                for p in first
            ]
            if any(link in LINKED for link in links):
                binding = "linked"
            elif all(link == "event_conflict" for link in links):
                binding = "conflict"
            else:
                binding = "unconfirmed"
            roles.append(
                {
                    **mark,
                    "role": role,
                    "state": state,
                    "binding": binding,
                    "operation_span": [sentence["start"] + x for x in evidence]
                    if evidence
                    else None,
                    "review_candidate": binding == "linked" and role in REVIEW_ROLES,
                }
            )
    return {
        "article_hash": digest(article),
        "input_hash": digest({"article": article, "first": first, "target": target}),
        "first": first,
        "target": target,
        "plain_dates": ordinary,
        "roles": roles,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, help="Private JSONL with article, first, and target."
    )
    parser.add_argument(
        "--out",
        required=True,
        help="New private JSONL file of source positions and date roles.",
    )
    args = parser.parse_args()
    with os.fdopen(
        os.open(args.out, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
        "w",
        encoding="utf-8",
    ) as out:
        for row in rows(args.input):
            out.write(
                canonical(compare(row["article"], row["first"], row["target"])) + "\n"
            )


if __name__ == "__main__":
    main()
