"""Check a stated link between adjacent, independently grounded headline clauses."""

import re

from .citation_witness import LIMIT, SUBJECT, measures

# These expressions identify a contributor role, not a particular topic or publisher.
DRIVER = re.compile(
    r"""(?:효자(?:는|로는)?|주역(?:은|으로는)?|견인차(?:는)?)\s*[‘“'"]?([\w가-힣]+)[’”'"]?"""
)
CONTRIBUTION = re.compile(
    r"(?:(?:전년|전월|전분기|전기)(?:보다|\s*대비)\s*[\d.,]+%\s*(?:성장|증가|감소)한\s+)?"
    r"(?P<actor>[가-힣A-Za-z0-9]+?)(?:\s*(?:분야|부문|업종|사업))?(?:은|는|이|가)\s+"
    r"(?P<metric>[가-힣A-Za-z0-9]+)\s*(?P<change>증가|성장|확대|감소|회복)(?:를|을)\s*"
    r"(?:이끌었다|견인했다|주도했다)[.!]?"
)
PERIOD = re.compile(
    r"\d{4}\s*년(?:도)?|\d+\s*(?:분기|월)|지난해|올해|내년|지난달|이달|내달|상반기|하반기"
)
RESTRICTED = re.compile(
    LIMIT.pattern
    + r"|아니|아닐|경우|예외|제외|한해|한할|전제|가능|라면|때만|다만|반면|그러나|하지만"
)
CHANGE = {
    "증가": ("증가", "성장", "확대", "늘", "상승", "회복", "돌파"),
    "성장": ("증가", "성장", "확대", "늘", "상승", "돌파"),
    "확대": ("확대", "늘", "증가"),
    "감소": ("감소", "축소", "줄", "하락"),
    "회복": ("회복",),
}


# Parse the change of the named metric in the title and its witness. A
# movement in a derivative (e.g. the width of a decline) has a different owner.
AMOUNT = r"[\d,.]+\s*(?:조|억|만|천)?\s*(?:달러|유로|위안|원|엔|명|건|개|톤|%)?"
DIRECT_CHANGE = re.compile(
    r"(?:은|는|이|가)?\s*(?P<amount>" + AMOUNT + r")?"
    r"(?:\s*\((?:[\d,.]+\s*(?:조|억|만|천)?\s*)+(?:원|달러|유로|엔)\))?"
    r"\s*(?:을|를)?\s*(?P<change>넘어섰다|늘었다|줄었다|올랐다|떨어졌다|"
    r"(?:증가|성장|확대|감소|회복|돌파|상승|하락)(?:했다|됐다)?)\s*[.!]?"
)
EVENT = {
    "넘어섰다": "돌파",
    "늘었다": "증가",
    "줄었다": "감소",
    "올랐다": "상승",
    "떨어졌다": "하락",
}


def direct_event(m):
    return EVENT.get(m["change"], m["change"].removesuffix("했다").removesuffix("됐다"))


def same_amount(left, right):
    if not left:
        return True
    if not right:
        return False
    # Do not use the source's parenthetical currency conversion as its
    # actual primary quantity; an exact typed monetary witness must match.
    a, b = measures(left), measures(right)
    if a[1] or b[1]:
        return a[1] == b[1] and a[0].strip() == b[0].strip()
    return re.sub(r"[\s,]", "", left) == re.sub(r"[\s,]", "", right)


def nominal(word):
    return re.sub(r"(?:에서는|에서|은|는|의)$", "", word)


def periods(text):
    return {m.replace(" ", "").removesuffix("도") for m in PERIOD.findall(text)}


def composition(parts, quotes, coverage, matrix, joint):
    """Return (witness, missing link). A missing link vetoes an apparent joint pass."""
    if len(parts) != 2 or len(quotes) != 2:
        return None, None
    first, second = parts[0]["claim"], parts[1]["claim"]
    driver = DRIVER.fullmatch(second.strip())
    ordered = sorted(range(2), key=lambda i: quotes[i]["id"])
    i, j = ordered
    a, b = quotes[i], quotes[j]
    texts = (a["text"], b["text"])
    # A single selected sentence may already express the whole relation. The
    # ordinary whole-title check still applies to it and every other retained quote.
    if a["id"] not in coverage[0]["support"] or b["id"] not in coverage[1]["support"]:
        return None, "contributor_not_bound" if driver and not (
            set(coverage[0]["support"]) & set(coverage[1]["support"])
        ) else None
    if b["id"] != a["id"] + 1:
        return None, "contributor_scope_unconfirmed" if driver else None

    if driver:
        stated = CONTRIBUTION.fullmatch(b["text"].strip())
        if not stated or driver[1] != stated["actor"]:
            return None, "contributor_or_relation_unconfirmed"
        topic = stated["metric"]
        if topic not in first or topic not in a["text"]:
            return None, "contribution_metric_unconfirmed"
        # Match the actual word, including an optional case suffix. Gross and net
        # figures or sector figures sharing only a suffix are different metrics.
        word = r"(?<![\w])" + re.escape(topic) + r"(?=[은는이가을를의를\s.,]|$)"
        if not re.search(word, first) or not re.search(word, a["text"]):
            return None, "contribution_metric_unconfirmed"
        direct = DIRECT_CHANGE.fullmatch(first.split(topic, 1)[1].strip())
        actual = DIRECT_CHANGE.fullmatch(a["text"].split(topic, 1)[1].strip())
        if (
            not direct
            or not actual
            or direct_event(direct) not in CHANGE[stated["change"]]
        ):
            return None, "contribution_direction_unconfirmed"
        if direct_event(actual) != direct_event(direct) or not same_amount(
            direct["amount"], actual["amount"]
        ):
            return None, "contribution_source_change_unconfirmed"
        before = first.split(topic, 1)[0].strip()
        named = a["text"].split(topic, 1)[0].strip()
        if before and (
            not named or nominal(before.split()[-1]) != nominal(named.split()[-1])
        ):
            return None, "contribution_owner_unconfirmed"
        # The headline's named owner(s) before the metric must occur in its witness.
        for owner in re.findall(r"[가-힣A-Za-z0-9]+", first.split(topic, 1)[0]):
            owner = re.sub(r"(?:에서는|에서|은|는|의)$", "", owner)
            if not owner or not re.search(
                r"(?<!\w)" + re.escape(owner) + r"(?:은|는|이|가|의|에서)?(?!\w)",
                a["text"].split(topic, 1)[0],
            ):
                return None, "contribution_owner_unconfirmed"
        if periods(first) != periods(a["text"]) or periods(b["text"]) - periods(
            a["text"]
        ):
            return None, "contribution_period_unconfirmed"
        if any(RESTRICTED.search(s) for s in texts):
            return None, "contribution_qualification_unconfirmed"
        # A literal role in the second sentence cannot rescue a weak or unrelated
        # first assertion. Ordinary successful joint NLI remains available.
        if min(matrix[0][i][m]["entailment"] for m in ("ko", "cross")) < 0.90:
            return None, None
        relation = dict(
            kind="explicit_contribution", topic=topic, contributor=driver[1]
        )
    else:
        # A second conservative lane for literal parallel facts about the same
        # actor and named object. An implicit, conditional or causal link stays held.
        actor = SUBJECT.match(first)
        if not actor or not all(
            SUBJECT.match(s) and SUBJECT.match(s)[1] == actor[1]
            for s in (second, *texts)
        ):
            return None, None
        if first.rstrip(".") != a["text"].strip().rstrip(".") or second.rstrip(
            "."
        ) != b["text"].strip().rstrip("."):
            return None, None
        objects = [
            set(re.findall(r"(?<!\w)([가-힣A-Za-z0-9]{2,}?)(?:을|를)(?=\s)", s))
            for s in texts
        ]
        if (
            not objects[0] & objects[1]
            or any(RESTRICTED.search(s) for s in texts)
            or periods(first) != periods(second)
        ):
            return None, None
        relation = dict(
            kind="parallel_statements",
            subject=actor[1],
            topic=sorted(objects[0] & objects[1])[0],
        )

    edges = (matrix[0][i], matrix[1][j], joint)
    if any(
        p["contradiction"] >= max(p["entailment"], p["neutral"])
        for edge in edges
        for p in edge.values()
    ):
        return None, "composition_conflicting_vote"
    return dict(relation, sentence_ids=[a["id"], b["id"]]), None
