"""Conservative checks on a verified sentence's role in a reader explanation."""

import re

from .citation_witness import ENDING, MEASURE, METRIC, SUBJECT, TOKEN, measures

UNCERTAIN = re.compile(
    r"(?:전망|예상|추정)(?:했|한|하|치|이다|된다|을|이|(?=$|[\s.]))|가능성|예정|(?:할|될|한다는|하겠다는)\s*계획|계획(?:이다|\s*단계)|검토\s*(?:중|단계)|목표(?:로|치)|전망치|예상치|할 것으로|될 것으로"
)
DENIAL = re.compile(
    r"(?<!\S)(?:안|못)\s+|않|아니|아닌|못했|못하|없|부인|취소|철회|무산|반려|미확정|미정|사실무근|오보|불발|제외"
)
RESTRICTION = re.compile(r"에게만|에만|에서만|한해서|한하여|경우에만|때만|한정")
UNIVERSAL = re.compile(r"모든|누구나|전원|전체|예외 없이")
# Starting and ending, approving and later revoking, and successive rate
# decisions can all occur during the same period. Opposite words alone cannot
# prove a contradiction. A directional outturn must name a shared reporting
# period and comparison base as well as the metric and the changed direction.
RISE = r"상승|증가|올랐|인상|확대"
FALL = r"하락|감소|내렸|인하|축소"
COMPARISON_BASE = re.compile(
    r"(?:전년|전분기|전월|전일|전장|직전\s*분기)(?:\s*동기)?\s*(?:대비|보다)"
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
CLAUSE_BREAK = re.compile(
    r"[,;…]|지만\s+|(?:했고|하고|했고도|했고서|했으며|했으나|했는데|반면)\s+"
)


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


# Only a terminal predicate asserts the event. Words in an earlier affirmative
# clause or in a quotation about a *different* action cannot supply the verb.
# Keep the entire local object/modifier phrase, including decimals and units.
EVENT_END = re.compile(
    r"(?P<stem>[가-힣A-Za-z0-9]+?)(?P<form>"
    r"하지\s*(?:않았다|않는다|못했다)|되지\s*(?:않았다|않는다|못했다)|"
    r"하였다|했다|한다|하다|되었다|됐다|된다|되다)$"
)


def explicit_event(clause):
    """Return a same-event witness only for an unambiguous finite assertion."""
    clause = clause.strip().rstrip(".!?。").strip()
    match = EVENT_END.search(clause)
    if not match:
        return None
    form = match["form"]
    prefix = clause[: match.start()]
    short = re.search(r"(?:^|(?<=\s))(?:안|못)\s+$", prefix)
    prefix = prefix[: short.start()] if short else prefix
    negated = bool(short or form.startswith(("하지", "되지")))
    if DENIAL.search(prefix) or DENIAL.search(match["stem"]):
        return None
    content = PERIOD_TOKEN.sub(
        lambda m: PERIOD_WORDS.get(m[0].replace(" ", ""), m[0]), prefix
    )
    # Subjects, amounts, conditions and other modifiers remain in the key.
    voice = "되다" if form.startswith(("되", "됐")) else "하다"
    return (re.sub(r"\s+", "", content) + match["stem"] + voice, negated)


def mismatched_predicate(claim, quote):
    """An explicit grammatical denial must name the event it actually negates."""
    claim_event = explicit_event(claim)
    quotes = [explicit_event(c) for c in CLAUSE_BREAK.split(quote)]
    if not claim_event:
        return True
    key, negative = claim_event
    return len(quotes) != 1 or quotes[0] != (key, not negative)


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


def restricted_scope_match(claim, quote):
    # Keep subject, predicate, and the surrounding object. Only the explicit
    # beneficiary/location may narrow. An omitted referent is not evidence.
    for broad in re.finditer(r"(?:모든|전체)\s+[가-힣]+?(에게|에서|에)(?=\s)", claim):
        for narrow in re.finditer(r"(에게|에서|에)만(?=\s)", quote):
            prefix = claim[: broad.start()]
            if broad[1] != narrow[1] or not quote.startswith(prefix):
                continue
            qualifier = quote[len(prefix) : narrow.start()]
            if re.fullmatch(r"[가-힣]+(?:\s+[가-힣]+){0,2}", qualifier):
                if claim[broad.end() :].strip(" .!?") == quote[narrow.end() :].strip(
                    " .!?"
                ):
                    return True
    return False


# Compare the set of possible values under one stated metric. Everything
# outside that one quantity must describe the same accounting/event frame.
APPROXIMATE = re.compile(
    r"대략|약(?=\s*\d)|가량|쯤|안팎|내외|가까|육박|전후|수준|추산|추정|잠정|평균|각각|범위|사이"
)
LOWER = {"최소": True, "적어도": True, "이상": True, "초과": False}
UPPER = {"최대": True, "많아야": True, "이하": True, "미만": False}


def numeric_event(text):
    matches = list(MEASURE.finditer(text))
    if len(matches) != 1 or APPROXIMATE.search(text):
        return None
    _, values, _ = measures(text)
    if len(values) != 1:
        return None
    ((value, unit),) = values
    m = matches[0]
    before, after = text[: m.start()].rstrip(), text[m.end() :].lstrip()
    pre = re.search(r"(?:최소|적어도|최대|많아야)$", before)
    post = re.match(r"이상|초과|이하|미만", after)
    # Compound or unrecognised qualifiers have no interval proof.
    if pre and post:
        return None
    if pre:
        before = before[: pre.start()]
    if post:
        after = after[post.end() :]
    bound = (pre or post)[0] if pre or post else ""
    # A repeated reporting threshold ("100억원을 넘었다", "120억원을 넘었다")
    # can be true twice. Only these unambiguous scalar assertions carry an
    # interval proof; other predicates go to review.
    if not re.fullmatch(
        r"(?:(?:을|를|이|가|은|는|으로|로)\s*)?"
        r"(?:확보했다|발표했다|공시했다|기록했다|보고했다|지급했다|수령했다|집계됐다|이다|이었다|였다|다)?[.!?]*",
        after.strip(),
    ):
        return None
    owner = re.search(
        r"(" + METRIC.pattern + r")(?:은|는|이|가|을|를|으로|이자)?\s*$", before
    )
    if not owner:
        return None
    metric = owner[1]
    after = re.sub(r"^(?:을|를)", "을", after.lstrip())
    after = re.sub(r"^(?:은|는)", "은", after)
    frame = re.sub(r"\s+", "", before + "◇" + after).strip(".!?")
    low = None if bound in UPPER else value
    high = None if bound in LOWER else value
    return (metric, unit, frame), (
        low,
        LOWER.get(bound, True),
        high,
        UPPER.get(bound, True),
    )


def separated_intervals(a, b):
    def precedes(left, right):
        hi, closed_hi = left[2:]
        lo, closed_lo = right[:2]
        return (
            hi is not None
            and lo is not None
            and (hi < lo or hi == lo and not (closed_hi and closed_lo))
        )

    return precedes(a, b) or precedes(b, a)


SPEAKER = re.compile(r'^\s*([가-힣A-Za-z·]{2,25})\s*(?:\\?["]|[“「])')
DIRECT_QUOTE = re.compile(r'“([^“”]+)”|「([^「」]+)」|\\?"([^"]+?)\\?"')
DIRECT_SPEECH = re.compile(
    r"^\s*(?:이?라(?:고|며|면서)|고|며)\s*"
    r"(?:말했|밝혔|경고했|설명했|강조했|주장했|덧붙였|답했|전망했|지적했|평가했)"
)
INDIRECT_SOURCE = re.compile(
    r"(?:발언|진술|자료|성명|인터뷰|글|말|전언)(?:을|를|이|가|의|에\s*따르)"
    r"|인용|전언|말한|전한|밝힌|보도한|작성한|발표한|주장한|전달한|대독|전재"
)
AFTER_ASSERTION = re.compile(
    r"(?P<verb>[가-힣A-Za-z0-9]+?)(?P<ending>했고|했으며|했지만|하였고|하였으며|하고|한\s+(?:뒤|후|다음)(?:에)?|"
    r"됐고|됐으며|됐지만|된\s+(?:뒤|후|다음)(?:에)?)\s+"
)


def utterance_words(text):
    words = text.strip().rstrip(".!").split()
    if words:
        words[-1] = re.sub(r"(?<=[가-힣])(?:하다|입니다|이다)$", "", words[-1])
    return tuple(re.sub(r"(?<=[가-힣])(?:은|는|이|가)$", "", w) for w in words)


def attributed_to(speaker, claim, quote):
    source = list(DIRECT_QUOTE.finditer(quote))
    headline = list(DIRECT_QUOTE.finditer(claim))
    if len(source) != 1 or len(headline) != 1:
        return False
    direct = source[0]
    # An embedded proposition can be quoted only to reject it. Compare the
    # whole utterance, preserving order, uncertainty and negation. No substring
    # or overlapping-keyword fallback can establish an attributed stance.
    statement = next(t for t in direct.groups() if t is not None)
    title_words = next(t for t in headline[0].groups() if t is not None)
    if utterance_words(statement) != utterance_words(title_words):
        return False
    return quote_speaker_matches(speaker, quote, direct)


def quote_speaker_matches(speaker, quote, direct):
    before = quote[: direct.start()].strip()
    if not DIRECT_SPEECH.match(quote[direct.end() :]) or INDIRECT_SOURCE.search(before):
        return False
    lead = SUBJECT.match(before)
    if lead:
        remainder = before[lead.end() :]
        return lead[1] == speaker and not re.search(
            r"(?:^|\s)[가-힣A-Za-z0-9]{2,}(?:은|는|이|가)(?=\s)", remainder
        )
    # A named speaker with an appositive professional title can immediately
    # introduce a direct quotation. An object mention cannot supply attribution.
    return bool(
        re.search(
            r"(?<![가-힣A-Za-z])"
            + re.escape(speaker)
            + r"(?:\s+(?:[가-힣A-Za-z]+\s+){0,3}(?:대표|회장|은행장|장관|의장|최고경영자)(?:\([A-Za-z]+\))?)?"
            r"(?:은|는|이|가|도|마저|조차)$",
            before,
        )
    )


# Recover a nonterminal clause only within a directly asserted event. A
# content clause under "misunderstood", "wished" or another attitude is not
# established by its past-tense matrix verb. Fail closed on other syntax.
MATRIX_FACT = re.compile(
    r"(?P<arg>.+?(?:을|를|이|가))\s+(?:확보|유치|발행|상환|매입|매각|지급|수령|완료|개시|종료|"
    r"출시|설립|개최|접수|선정|채택|조달|착공|상장|인수|발표|공시|기록|확정|변경|제출|체결)"
    r"(?:했다|하였다|됐다|되었다)[.!?]*$"
)
EMBEDDED = re.compile(
    r"다고|라고|다는|라는|다며|고자|려고|려는|하고픈|하고\s*싶|할\s|한\s|하는\s|"
    r"했을|한다면|했으면|하기|했겠|했는|했다는|계획|방침|의향|추측|오해|착각|사실무근|가정|조건|정정|부인"
)


def has_asserted_clause(claim, quote):
    wanted = explicit_event(claim)
    if not wanted or wanted[1] or not AFTER_ASSERTION.search(quote):
        return False
    last = list(AFTER_ASSERTION.finditer(quote))[-1]
    matrix = quote[last.end() :].strip()
    fact = MATRIX_FACT.fullmatch(matrix)
    if not fact or EMBEDDED.search(fact["arg"]) or UNCERTAIN.search(quote):
        return False
    start = 0
    anchors = ""
    for match in AFTER_ASSERTION.finditer(quote):
        verb = "됐다" if match["ending"].startswith(("됐", "된")) else "했다"
        fragment = quote[start : match.start()] + match["verb"] + verb
        if explicit_event(fragment) == wanted or (
            anchors
            and not event_actors(fragment)
            and explicit_event(anchors + fragment) == wanted
        ):
            return True
        # Only inherit an explicit actor and date. New actors replace prior
        # attribution and a conflicting local date never borrows the old one.
        head = re.match(r"^\s*([가-힣A-Za-z0-9]+(?:은|는|이|가)\s+)", fragment)
        if head:
            anchors = head[0]
            date = PERIOD_TOKEN.match(fragment, head.end())
            if date:
                anchors += date[0] + " "
        start = match.end()
    final = quote[start:]
    return explicit_event(final) == wanted or bool(
        anchors
        and not event_actors(final)
        and explicit_event(anchors + final) == wanted
    )


def support_conflict(claim, quote, *, joint):
    if UNCERTAIN.search(quote) and not UNCERTAIN.search(claim):
        return "forecast_or_plan_used_as_fact"
    intention = r"하고\s*싶|하길\s*바라|했으면\s*하는|하려는\s*(?:의사|의향)"
    if re.search(intention, quote) and not re.search(intention, claim):
        return "support_intention_unconfirmed"
    attributed = SPEAKER.match(claim)
    if attributed:
        if not attributed_to(attributed[1], claim, quote):
            return "support_attribution_unconfirmed"
    else:
        actors, witnesses = event_actors(claim), event_actors(quote)
        if actors and witnesses and not actors.issubset(witnesses):
            return "support_actor_unconfirmed"
    needed, observed = event_periods(claim), event_periods(quote)
    if needed and (observed or not joint) and not needed.issubset(observed):
        return "support_period_unconfirmed"
    if bool(DENIAL.search(claim)) != bool(DENIAL.search(quote)):
        return "support_polarity_unconfirmed"
    # A proven multi-sentence composition has separate witnesses for each
    # action. Do not require every one of its sentences to repeat the title.
    if not joint:
        if explicit_event(claim) and AFTER_ASSERTION.search(quote):
            if has_asserted_clause(claim, quote):
                return None
            if event_actors(claim) and event_actors(claim) != event_actors(quote):
                return "support_actor_unconfirmed"
            return "support_clause_unconfirmed"
        title_action = EVENT_END.search(claim.strip().rstrip(".!?"))
        cited_action = EVENT_END.search(quote.strip().rstrip(".!?"))
        if (
            title_action
            and cited_action
            and title_action["stem"] != cited_action["stem"]
        ):
            return "support_action_unconfirmed"
        targets, objects = set(OBJECT.findall(claim)), set(OBJECT.findall(quote))
        if targets and objects and targets.isdisjoint(objects):
            return "support_object_unconfirmed"
        if MEASURE.search(claim) and MEASURE.search(quote):
            a, b = numeric_event(claim), numeric_event(quote)
            if a and b and a[0] != b[0]:
                return "support_measure_scope_unconfirmed"
    return None


def role_gap(claim, quote, kind, *, joint=False):
    """A strong NLI score alone cannot turn silence into a rebuttal or a forecast into a fact."""
    if kind == "support":
        return support_conflict(claim, quote, joint=joint)
    actors, witnesses = event_actors(claim), event_actors(quote)
    if actors and witnesses and (actors != witnesses or len(actors) != 1):
        return "counter_actor_unconfirmed"
    if event_periods(claim) != event_periods(quote):
        return "counter_period_unconfirmed"
    return counter_relation_gap(claim, quote)


def counter_relation_gap(claim, quote):
    """Evaluate the remaining counter checks after actor and period agreement."""
    if bool(UNCERTAIN.search(claim)) != bool(UNCERTAIN.search(quote)):
        return "counter_certainty_unconfirmed"
    if unrelated_denial(claim, quote):
        return "counter_object_unconfirmed"
    if bool(DENIAL.search(quote)) != bool(DENIAL.search(claim)):
        if mismatched_predicate(claim, quote):
            return "counter_predicate_unconfirmed"
        return None
    if re.sub(r"[\s.!?]+$", "", claim) == re.sub(r"[\s.!?]+$", "", quote):
        return "same_assertion_not_counter"
    if not event_terms(claim) & event_terms(quote):
        return "counter_event_unconfirmed"
    if UNIVERSAL.search(claim) and RESTRICTION.search(quote):
        return (
            None
            if restricted_scope_match(claim, quote)
            else "counter_scope_unconfirmed"
        )
    if (re.search(RISE, claim) and re.search(FALL, quote)) or (
        re.search(FALL, claim) and re.search(RISE, quote)
    ):

        def frame(text):
            return re.sub(r"\s+", "", re.sub(RISE + "|" + FALL, "◇", text)).rstrip(
                ".!?"
            )

        if frame(claim) != frame(quote):
            return "counter_predicate_unconfirmed"
        if not (
            METRIC.search(claim)
            and COMPARISON_BASE.search(claim)
            and PERIOD_TOKEN.search(COMPARISON_BASE.sub("", claim))
        ):
            return "counter_change_basis_unconfirmed"
        return None
    if MEASURE.search(claim) and MEASURE.search(quote):
        a, b = numeric_event(claim), numeric_event(quote)
        if not a or not b or a[0] != b[0]:
            return "counter_measure_scope_unconfirmed"
        if not separated_intervals(a[1], b[1]):
            return "counter_measure_ranges_overlap"
        return None
    return "explicit_counter_relation_missing"


def checked_role(claim, quote, kind, scores, *, combined=False):
    """Use the bound forward NLI record; structured and joint evidence keep their own proof."""
    from .citation_witness import rate_witness

    gap = role_gap(claim, quote, kind, joint=combined)
    if gap:
        return gap
    if kind == "support" and scores and not combined and not rate_witness(claim, quote):
        if all(
            p["entailment"] <= max(p["neutral"], p["contradiction"])
            for p in (scores["ko"], scores["cross"])
        ):
            return "independent_support_unconfirmed"
    return None
