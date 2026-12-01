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


# Only square metres have a verified cross-notation conversion. Match the
# entire number so a suffix of a larger amount cannot become a second witness.
AREA = re.compile(
    rf"(?<![\d.,조억만천])(?P<sign>[+−-])?"
    rf"(?P<amount>(?:{NUM}\s*억\s*)?(?:{NUM}\s*만\s*)?(?:{NUM}\s*천\s*)?(?:{NUM})?)"
    r"\s*(?:㎡|m²|m2(?!\d)|제곱미터)(?![²\d])"
)
AREA_PART = re.compile(rf"({NUM})\s*(억|만|천)?")
AREA_UNIT_OTHER = re.compile(r"\d\s*(?:평(?!균)|ha\b|헥타르|㎢|km²|제곱킬로미터)", re.I)
AREA_OWNER = re.compile(
    r"([가-힣A-Za-z0-9]+(?:용지|구역|지구|부지|단지|센터|공장|지점|법인|지사|회사|건물)|[A-Za-z]\d*동)"
)
AREA_METRIC = re.compile(r"(전용|공용|건축|계약|대지|공급|임대|연)\s*면적")
AREA_PARTIAL = re.compile(r"일부|부분|세부|중에서|그중|이\s*중|가운데")
AREA_TOTAL = re.compile(r"(?<![가-힣])(?:총(?:면적|규모)?|전체|합계)")
AREA_ROUND = re.compile(
    r"(?<!\d)(\d+)\s*차(?=[\s.,·…]|$|분양|공급|에서는|에서|에는|분은|[는의])"
)
AREA_BOUND = re.compile(r"가량|정도|내외|안팎|이상|이하|미만|초과")
AREA_PREFIX = re.compile(r"(최대|최소|적어도|많아야|약)\s*$")


def area_value(m):
    value = sum(
        Decimal(n.replace(",", ""))
        * {"억": 10**8, "만": 10**4, "천": 1000, "": 1}[scale]
        for n, scale in AREA_PART.findall(m["amount"])
    )
    return -value if m["sign"] in ("-", "−") else value


def area_model_text(text):
    # Only spelling changes. All source words, qualifications and sentence IDs
    # are retained; dimensional and scope checks always use the original text.
    return AREA.sub(
        lambda m: (
            format(area_value(m), "f") + "제곱미터" if m["amount"].strip() else m[0]
        ),
        text,
    )


def area_facts(text):
    facts = []
    last = 0

    def capture(m):
        nonlocal last
        amount = m["amount"].strip()
        if not amount:
            return m[0]
        value = area_value(m)
        # Do not inherit a previous field's label, even in a single sentence
        # containing a total followed by a breakdown.
        left = re.split(
            r"[.!?;:…]|\s(?:반면|그리고|이며|이고)\s", text[last : m.start()]
        )[-1].rstrip()
        right = text[m.end() :].lstrip()
        last = m.end()
        bounds = AREA_PREFIX.search(left), AREA_BOUND.match(right)
        bound = tuple(b[1] if i == 0 else b[0] for i, b in enumerate(bounds) if b)
        owners = AREA_OWNER.findall(left)
        field = re.search(
            r"([가-힣A-Za-z0-9]+?)의?\s+(?:총)?면적(?:은|는|이|가|을|를)?\s*(?:약|최대|최소)?$",
            left,
        )
        if field and field[1] not in (
            "총",
            "전체",
            "공급",
            "임대",
            "전용",
            "공용",
            "부지",
            "일부",
            "부분",
            "세부",
        ):
            owners.append(field[1])
        metrics = AREA_METRIC.findall(left)
        scale = (
            "part"
            if AREA_PARTIAL.search(left)
            else "total"
            if AREA_TOTAL.search(left)
            else ""
        )
        # Per-unit prices and interval endpoints cannot establish a point area.
        comparable = not (
            right.startswith(("당", "~", "∼", "에서", "당의"))
            or left.endswith(("~", "∼"))
            or re.search(r"\d\s*[조억만천백십]\s*$", left)
            or re.match(r"(?:는|은|가|이)\s*(?:그중|일부|부분)", right)
        )
        facts.append(
            (
                value,
                bound,
                scale,
                owners[-1] if owners else "",
                metrics[-1] if metrics else "",
                comparable,
                frozenset(AREA_ROUND.findall(left)),
            )
        )
        return " "

    return AREA.sub(capture, text), facts


def area_comparison(claim, quote, *, first_area_round=frozenset()):
    left, required = area_facts(claim)
    right, source = area_facts(quote)
    gaps = []
    if AREA_UNIT_OTHER.search(claim):
        gaps.append("area_unit_unverified")
    if not (required or source):
        return left, right, gaps
    claim_rounds = frozenset(AREA_ROUND.findall(claim))
    if claim_rounds - set(AREA_ROUND.findall(quote)) - first_area_round:
        gaps.append("supply_round")
    for value, bound, scope, owner, metric, comparable, local_rounds in required:
        requested_round = local_rounds or claim_rounds

        def matches(index, fact):
            n, qualifier, quoted_scope, named, measure, plain, quoted_rounds = fact
            if index == 0 and not quoted_rounds:
                quoted_rounds = first_area_round
            if requested_round and (
                len(requested_round) != 1 or requested_round != quoted_rounds
            ):
                return False
            if not (comparable and plain and value == n and qualifier == bound):
                return False
            if (
                scope
                and scope != quoted_scope
                or owner
                and owner != named
                or metric
                and metric != measure
            ):
                return False
            if (
                not scope
                and not owner
                and (
                    quoted_scope == "part"
                    or named
                    and quoted_scope != "total"
                    or measure
                    and not metric
                    and measure not in ("공급",)
                )
            ):
                return False
            # An implicit headline total needs an identified total if the quote
            # contains several figures (e.g. an allocation and two subareas).
            return bool(scope or owner or len(source) == 1 or quoted_scope == "total")

        if not any(matches(i, fact) for i, fact in enumerate(source)):
            gaps.append(f"area:{value:f}㎡")
    return left, right, gaps


AREA_SITE = re.compile(
    r"^이곳은\s+(?P<site>[가-힣A-Za-z0-9]{2,})\s+(?:거점\s+)?(?:지구|단지|구역|부지)(?:로|로서|이며|이며,)\s+"
    r"(?:공급|분양)\s*(?:규모|면적)(?:는|은|가|이)\s*총\s*(?:\d+\s*필지\s*)?(?=\d)"
)
FOREIGN_SCOPE = re.compile(
    r"별도\s*(?:사업|부지|단지)|다른\s*(?:사업|부지|단지)|타\s*사업"
)


def supplies_site(text, site, rounds):
    if (
        len(AREA_ROUND.findall(text)) != 1
        or LIMIT.search(text)
        or re.search(
            r"제외|별도|비교|대신|아니라|보류|연기|무산|사실무근|미확정|조건부|오보|철회",
            text,
        )
    ):
        return False
    # The place must govern the allocation itself. An earlier comparison or
    # an agency introducing the project does not name the allocated site.
    place = re.escape(site)
    numbered = re.escape(next(iter(rounds))) + r"\s*차\s*(?:분양|공급)"
    direct = r"(?<!\w)" + place + r"\s*(?:거점\s+)?(?:지구|단지|구역|부지)(?:의)?\s+"
    if re.search(direct + numbered, text):
        return True
    alias = (
        r"[가-힣A-Za-z0-9]+\s*\(\s*이하\s+" + place + r"\s*\)\s+"
        r"(?:[가-힣]{2,6}\s+)?[가-힣]{1,12}(?:동|읍|면|구|군)\s+"
        r"(?:[가-힣]{1,8}[·ㆍ])?[가-힣]{1,8}(?:용지|부지)\s+"
    )
    return bool(re.search(alias + numbered, text))


def mixed_round_gaps(title, quotes):
    # The quantity and round have to share an allocation, even when just one
    # round number occurs. Separate mentions in different sentences do not bind.
    rounds = frozenset(AREA_ROUND.findall(title))
    if not rounds or not area_facts(title)[1]:
        return []
    ordered = sorted(quotes, key=lambda q: q["id"])
    text = ". ".join(q["text"] for q in ordered)
    if FOREIGN_SCOPE.search(text):
        return ["area_allocation_unconfirmed"]
    direct = area_comparison(title, text)[2]
    if not direct or len(ordered) != 2 or len(rounds) != 1:
        return direct
    first, second = ordered
    site = AREA_SITE.match(second["text"].strip())
    if (
        second["id"] != first["id"] + 1
        or not site
        or frozenset(AREA_ROUND.findall(first["text"])) != rounds
        or AREA_ROUND.search(second["text"])
        or not supplies_site(first["text"], site["site"], rounds)
    ):
        return direct
    return area_comparison(title, second["text"], first_area_round=rounds)[2]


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
