"""Surface witnesses for amounts and complementary actions in Korean headlines."""

from decimal import Decimal
import re


def model_claim(text):
    """Expand display notation for NLI without changing original title offsets."""
    text = re.sub(r"(?<=%)\s*↑$", " 상승", text)
    return re.sub(r"(?<=%)\s*↓$", " 하락", text)


# A bare Korean scale can count people, shares or money. Resolve money only in
# a financial context, and never discard an explicit unit or currency.
NUM = r"\d+(?:,\d{3})*(?:\.\d+)?"
MEASURE = re.compile(
    rf"(?<![\d.,])(?P<sign>[+−-])?(?P<symbol>[$€£¥₩])?(?:(?P<trillion>{NUM})\s*조\s*(?=\d))?"
    rf"(?:(?P<hundred_million>{NUM})\s*억\s*(?=\d))?(?:(?P<ten_thousand>{NUM})\s*만\s*(?=\d))?(?P<num>{NUM})\s*"
    r"(?:(?P<percent>%\s*(?:포인트|[pP])|퍼센트포인트|%|퍼센트)"
    r"|(?P<scale>조|억|만)\s*(?P<unit>달러|유로|위안|엔|원|명|건|주|개|배럴|톤)?"
    r"|(?P<currency>달러|유로|위안|엔|원))"
)
MONEY_NOUN = r"(?:투자금?|자금|매출액?|영업이익|순이익|손실|적자|흑자|예산|대금|수익|자산|대출|보증액?|지원금|배당금?|거래액)"
MONEY_BEFORE = re.compile(
    MONEY_NOUN + r"(?:이|가|은|는|을|를)?\s*(?:(?:총|약|최대|최소)\s*)?$"
)
MONEY_AFTER = re.compile(r"^(?:규모의?\s*)?(?:후속|신규|전략적?)?\s*" + MONEY_NOUN)
BARE_END = re.compile(
    r"^(?:$|[.,!?…)]|(?:규모|이상|이하|미만|초과|가량|안팎|내외|유치|확보)(?:$|\s|[.,!?…]))"
)
SCALE = {None: 1, "만": 10**4, "억": 10**8, "조": 10**12}
METRIC = re.compile(
    r"영업이익|순이익|매출(?:액)?|영업손실|거래액|배당금|지원금|투자금|보증액"
)
BOUND = re.compile(r"가까이|가량|안팎|내외|이상|이하|미만|초과|대(?:[의에를가인\s]|$)")


def measures(text):
    values = {}
    owners = {}

    def capture(m):
        unit = m["currency"] or m["unit"]
        if m["symbol"]:
            symbol_unit = {
                "$": "달러",
                "€": "유로",
                "£": "파운드",
                "₩": "원",
                "¥": "¥",
            }[m["symbol"]]
            if unit and unit != symbol_unit:
                unit = symbol_unit + "/" + unit
            else:
                unit = symbol_unit
        if m["percent"]:
            unit = "pp" if re.search(r"[pP]|포인트", m["percent"]) else "%"
        if not unit:
            # Infer won only from a local monetary phrase. An unknown
            # following unit (views, downloads, etc.) must stay untyped.
            before, after = text[: m.start()].rstrip(), text[m.end() :].lstrip()
            if not (
                MONEY_AFTER.match(after)
                or (MONEY_BEFORE.search(before) and BARE_END.match(after))
            ):
                return m[0]
            unit = "원"
        n = Decimal(m["num"].replace(",", "")) * SCALE[m["scale"]]
        for part, scale in (
            ("trillion", 10**12),
            ("hundred_million", 10**8),
            ("ten_thousand", 10**4),
        ):
            if m[part]:
                n += Decimal(m[part].replace(",", "")) * scale
        if m["sign"] in ("-", "−"):
            n = -n
        key = (n, unit)
        before = text[: m.start()].rstrip()
        after = text[m.end() :].lstrip()
        bound = BOUND.match(after)
        prefix = re.search(r"(?:약|최대|최소|적어도|최고|최저)$", before)
        qualifier = (prefix[0] if prefix else "", bound[0].strip() if bound else "")
        values.setdefault(key, set()).add(qualifier)
        owner = re.search(
            r"(" + METRIC.pattern + r")(?:은|는|이|가|을|를|으로|이자)?\s*$", before
        )
        if owner:
            owners.setdefault(
                owner[1].removesuffix("액")
                if owner[1].startswith("매출")
                else owner[1],
                set(),
            ).add(key)
        return " "

    remainder = MEASURE.sub(capture, text)
    return remainder, values, owners


def measure_gaps(required, owners, evidence, source_owners):
    gaps = [
        f"measure_owner:{k}"
        for k, v in owners.items()
        if (k in source_owners and not v <= source_owners[k])
        or (
            k not in source_owners
            and any(v & other for other in source_owners.values())
        )
    ]
    return gaps + [
        f"measure:{n:f}{unit}"
        for (n, unit), qualifiers in required.items()
        if not qualifiers.issubset(evidence.get((n, unit), set()))
    ]


# Require explicit co-reference rather than using proximity alone. Both
# sentences must name the same grammatical subject and another title topic.
SUBJECT = re.compile(r"^\s*([가-힣A-Za-z][가-힣A-Za-z0-9]{1,20}?)(?:은|는|이|가)(?=\s)")
TOKEN = re.compile(r"[가-힣A-Za-z0-9]+")
ENDING = re.compile(
    r"(?:하였다|했다|한다|됐다|하고|했고|하며|했으며|했다가|한다는|에서|으로|에게|까지|부터|의|은|는|이|가|을|를)$"
)
TIME = re.compile(
    r"지난해|올해|내년|지난달|이달|내달|어제|오늘|내일|상반기|하반기|전년|금년|작년|(?:다음|지난|이번)\s*(?:분기|달|주|해)"
)
LIMIT = re.compile(
    r"(?:^|\s)(?:안|못)\s|않|못했|못하|아니|없|아직|오보|허위|부인|철회|취소|반려|미정|예정|예상|검토|전망|계획|목표|가능성|조건부|경우|한해서|한정|추정"
)


def joint_witnesses(title, quotes):
    if len(quotes) != 2 or any(q["kind"] != "support" for q in quotes):
        return False
    first, second = sorted(quotes, key=lambda q: q["id"])
    if second["id"] != first["id"] + 1 or any(
        re.search(r"\d", s) for s in (title, first["text"], second["text"])
    ):
        return False
    actor = SUBJECT.match(title)
    if not actor or LIMIT.search(title):
        return False
    # The coordinated actions must be asserted about this same subject.
    clauses = re.split(r"(?<=[고며])\s+", title)
    if len(clauses) != 2:
        return False

    def words(s):
        return {
            t
            for word in TOKEN.findall(s)
            if len(t := ENDING.sub("", word)) >= 2 and t != actor[1]
        }

    required = words(title)
    links = []
    for q in (first, second):
        s = q["text"]
        subject = SUBJECT.match(s)
        if (
            not subject
            or subject[1] != actor[1]
            or LIMIT.search(s)
            or set(TIME.findall(s)) != set(TIME.findall(title))
        ):
            return False
        links.append(words(s) & required)
    a, b = links
    return bool(
        a & b and a - b and b - a and words(clauses[0]) <= a and words(clauses[1]) <= b
    )


CONDITION = re.compile(
    r"않는\s*한|않으면|못하면|경우에만|때에만|한해서|한하여|해야만|추첨"
)
FINANCIAL_METRICS = (
    ("매출", "판매액"),
    ("영업이익", "영업익"),
    ("순이익", "순익"),
    ("영업손실",),
)
INTERVAL = re.compile(r"(?:\d+|한|두|세)\s*(?:개월|달|년|주|일)\s*만에")


def meaning_gaps(claim, quote):
    gaps = []
    if RATE_TITLE.fullmatch(claim.strip()) and not rate_witness(claim, quote):
        gaps.append("rate_binding")
    cc, qc = set(CONDITION.findall(claim)), set(CONDITION.findall(quote))
    if qc - cc:
        gaps.append("conditional_scope")
    for names in FINANCIAL_METRICS:
        if any(n in claim for n in names) and not any(n in quote for n in names):
            gaps.append("metric:" + names[0])
    if INTERVAL.search(claim) and INTERVAL.search(quote):
        extreme = r"최고|최저"
        if re.search(
            extreme, quote[INTERVAL.search(quote).end() :][:12]
        ) and not re.search(extreme, claim):
            gaps.append("interval_measures_extreme")
    return gaps


RATE_TITLE = re.compile(
    rf"(?P<subject>[가-힣A-Za-z][가-힣A-Za-z0-9]{{1,24}})\s+(?P<n>{NUM})%\s*(?P<dir>↑|↓|상승|하락)"
)
UP = ("올랐다|뛰었다|상승했다", "오른|뛴|상승한")
DOWN = ("내렸다|떨어졌다|하락했다", "내린|떨어진|하락한")


def rate_witness(claim, quote):
    headline = RATE_TITLE.fullmatch(claim.strip())
    if (
        not headline
        or LIMIT.search(quote)
        or CONDITION.search(quote)
        or re.search(
            r"""했다가|반락|반전|장중|한때|기대|소문|루머|풍문|가정|가령|만약|[“”‘’"'「」『』]""",
            quote,
        )
    ):
        return False
    direct, modifier = UP if headline["dir"] in ("↑", "상승") else DOWN
    # Accept either a final assertion or a modifier completed by an actual
    # index-level close. A reported verb prefix alone is not an assertion.
    level = rf"{NUM}(?:만\s*{NUM})?"
    predicate = rf"(?:(?:{direct})|(?:{modifier})\s+{level}(?:을|를|로)\s*(?:기록했다|장을 마쳤다))"
    # Bind the rate to the named subject and actual movement in the same clause.
    # An optional absolute change in points can precede a percentage in parentheses.
    pattern = (
        r"(?:^|,\s+)\s*(?:[가-힣A-Za-z0-9]+\s+중심의\s+)?"
        + re.escape(headline["subject"])
        + r"(?:지수)?(?:는|은|가|이)\s*(?:(?:전장|전일|전월|전년|전분기)(?:보다|\s*대비)\s*)?"
        + rf"(?:{NUM}\s*포인트\s*\(\s*)?(?P<n>{NUM})%(?!포인트|[pP])\s*\)?\s*{predicate}[.!]?\s*$"
    )
    matches = list(re.finditer(pattern, quote))
    return len(matches) == 1 and Decimal(matches[0]["n"].replace(",", "")) == Decimal(
        headline["n"].replace(",", "")
    )
