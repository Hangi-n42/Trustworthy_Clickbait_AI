"""Bind a private review excerpt to a verbatim, contiguous reporting clause."""

import itertools
import re
from functools import lru_cache

# Keep offsets in the original body, including literal backslashes in the release.
MARK = re.compile(r'\\*["“”]')
JOIN = re.compile(r"\s*(?:이?라며|[이]?라면서|면서|며)[,，]?\s*")
TITLE = r"(?:대표|지사장|사장|의장|총재|연구원|위원장|이사|관계자|회장|부장|위원|장관|대통령)"
ROLE = rf"(?:[가-힣A-Za-z0-9·]+\s+){{0,4}}(?:[가-힣]*{TITLE}|측)"
NAME = rf"(?:{ROLE}|[가-힣A-Za-z0-9·]{{2,18}})"
# An addressee or a contrast is not the grammatical speaker. Match a single
# explicit peripheral phrase; never search backwards for the nearest name.
TIME = r"(?:이날|이달|그날|당일|어제|오늘|최근|당시|지난달|지난해|오전|오후|(?:지난|오는)\s+\d{1,2}일|\d{1,2}일)"
CONTEXT_NOUN = r"(?:[가-힣A-Za-z0-9·]+\s+){0,3}[가-힣A-Za-z0-9·]{1,18}"
PERIPHERAL = (
    rf"(?:(?P<other>{CONTEXT_NOUN})(?:에게|한테|께|[와과]\s+달리|에\s+따르면|에서)\s+)?"
)
SUBJECT = re.compile(
    rf"(?:{TIME}\s+)?{PERIPHERAL}(?:{TIME}\s+)?(?P<speaker>{NAME})(?:은|는|이|가)\s+"
)
VERB = r"(?:말했다|밝혔다|강조했다|설명했다|전망했다|덧붙였다|전했다|발표했다|예상했다|주장했다)"
END = re.compile(rf"\s*(?:이?라고|이?라|고)\s*{VERB}[.!?。](?=\s|$)")
ADVERB = re.compile(
    r"(?:(?:이날|이어|또|지난|오는|\d{1,2}일|[가-힣A-Za-z]{2,8}(?=\s+[^\s]+(?:간담회|회의|회견)에서)|[가-힣A-Za-z0-9]+(?:에서|에))\s+)*"
)
POST = re.compile(
    rf'(?P<detail>[^.!?。\n"“”]{{0,90}}?)이\s*같이\s*{VERB}[.!?。](?=\s|$)'
)
# A following subject alone cannot own the preceding quote. Only accept a
# backward reference, optionally qualified by time/place or the reported topic.
POST_DETAIL = re.compile(
    r"(?:(?:[^,.!?'‘’\n]{1,60}(?:계획|목표|전망|방침|배경|견해|입장|결과|이유)(?:을|를|에 대해)|"
    r"[^,.!?'‘’\n]{1,65}(?:자리|회견|간담회|회의|현장)에서|이날)\s*)?"
)
DEPENDENT = re.compile(
    r"(?:했다고|밝혔다고|말했다고|전했다고)(?:\s|$)"
    r"|(?:다고|라고|다는|라는|라며|다며)[^\n]*(?:보도|전했|전하|전한|전해|알렸|알려)"
    r"""|["“”‘’'「」『』]|(?:라고|다고|라며|다며)\s*[^.]{0,20}(?:전했|밝혔|말했|설명했|강조했)|이\s*같이|[습입]니다[.!?]"""
)
# Quoted product/event names followed by an explicit Korean noun particle
# are printed untouched; only their punctuation is ignored during speech detection.
NOUN_TEXT = r"[가-힣A-Za-z0-9· ]{1,45}"
NOMINAL = re.compile(rf"(?:'{NOUN_TEXT}'|‘{NOUN_TEXT}’)(?=의\s|에서\s)")
OTHER_MARK = re.compile(r"(?<![A-Za-z])'|'(?![A-Za-z])|[‘’「」『』]")
MAX_CONTEXT = 600  # Conservative private preview budget in source characters.


def last_reporting_boundary(body, pairs, limit):
    # A newline can be inside the missing quote. Keep only the prefix through
    # the last closed quote with an explicit reporting predicate.
    for _, end in reversed(pairs):
        if end <= limit and (verb := END.match(body, end, limit)):
            return verb.end()
    return 0


CLOSING_PARTICLE = re.compile(r"\s*(?:이?라고|이?라며|이?라는|고\s)")


def quote_ranges(body):
    """Keep verified pairs before the first damaged passage and fence off the suffix."""
    ranges = []
    opening = None
    for m in MARK.finditer(body):
        ch = m.group()[-1]
        if opening is None:
            if ch == "”" or (ch == '"' and CLOSING_PARTICLE.match(body, m.end())):
                return ranges, last_reporting_boundary(body, ranges, m.start())
            opening = m
        else:
            if (opening.group()[-1], ch) not in {('"', '"'), ("“", "”")} or not body[
                opening.end() : m.start()
            ].strip():
                return ranges, opening.start()
            ranges.append((opening.start(), m.end()))
            opening = None
    return ranges, opening.start() if opening else len(body)


@lru_cache(maxsize=1)
def morphology():
    try:
        from kiwipiepy import Kiwi
    except ImportError as exc:
        raise RuntimeError(
            "install clue-model-pipeline[attribution] for source attribution"
        ) from exc
    return Kiwi(num_workers=1)


@lru_cache(maxsize=512)
def nominal_identity(label):
    # Check the whole remaining name as a noun phrase. A particle, adverb or
    # relative clause cannot become part of a badge, even for a novel word.
    words = label.split()
    tokens = [
        t for t in morphology().tokenize(label + "는 밝혔다.") if t.start < len(label)
    ]
    nominal = {"NNP", "NNG", "SL", "SN", "XPN", "XSN", "XR", "SH"}
    if not tokens or any(t.tag not in nominal for t in tokens):
        return False
    # Long strings of common nouns may be temporal/locative preambles. Require
    # independent grammatical support for a multiword institutional/person name.
    return len(words) <= 2 or any(
        t.tag == "NNP" for t in tokens if t.start < label.rfind(" ")
    )


def identified(label):
    # Unresolved pronouns and surname-only job titles cannot identify the source.
    return not (
        not nominal_identity(label)
        or re.search(
            r"(?:이날|당시|지난달|이후|이전|직후|직전|반면|한편|당일|현재|오늘|최근|오전|오후|자리|현장|앞|옆|뒤|중|후)\s",
            label,
        )
        or re.search(TITLE + r"\s", label)
        or label in {"그", "그녀", "그들", "그것", "자신", "이들", "이", "그분"}
        or re.match(r"^(?:그|이|한|앞서|이어|하지만|그러나)\s", label)
        or re.fullmatch(r"[가-힣] " + TITLE, label)
        or re.search(
            r"(?:[은는이가을를와과의]|면서|지만|에게|한테|께|에서|부터|보다|처럼|대신|달리|만난|향해)\s",
            label,
        )
    )


# The newspaper may report somebody else's statement. Bind the two grammatical
# roles separately and display the entire indirect sentence, including its verb.
RELAY = re.compile(
    rf"(?P<speaker>{ROLE})(?:은|는|이|가)\s+(?P<claim>.+?)"
    rf"{VERB}고\s+(?P<source>[가-힣A-Za-z]+(?:통신|신문|방송))"
    r"(?:은|는|이|가)\s+(?:보도했다|전했다)[.!?]"
)
# Only the subject of this reporting clause can receive an anonymous badge.
MINUTES = re.compile(
    r"[^.!?]{0,95}?(?P<source>[가-힣A-Za-z]+\s+(?:의사록|회의록))"
    r"(?:\([^()]{1,24}\))?에 따르면\s+(?:[가-힣 ]{1,30}에서\s+)?"
    r"(?P<speaker>한 (?:위원|의원|관계자))은\s+"
    r"(?:[^.!?]{1,100}(?:지적|언급|강조)하면서\s+)?"
)


def narration(sentence, start=None):
    start = sentence["start"] if start is None else start
    return {
        "id": sentence["id"],
        "kind": "narration",
        "start": start,
        "end": sentence["end"],
        "context_start": start,
        "context_end": sentence["end"],
    }


SHORT_ROLE = re.compile(rf"(?P<surname>[가-힣]) (?P<title>{TITLE})")
PERSON_ROLE = re.compile(
    rf"(?P<person>[가-힣]{{2,5}}(?: [가-힣]{{1,4}})?) (?P<title>{TITLE})"
    r"(?:\([가-힣]{1,5}\))?(?:은|는|이|가)\s+"
)


def has_named_subject(text):
    return any(
        word.tag in {"NNP", "NP"} and particle.form in {"은", "는", "이", "가"}
        for word, particle in itertools.pairwise(morphology().tokenize(text))
    )


def prior_identity(body, pool, left, label):
    """Resolve an abbreviated speaking subject only to a nearby named speaker."""
    short = SHORT_ROLE.fullmatch(label)
    if not short:
        return None
    surname, title = short.groups()
    anchors = []
    for index, sentence in enumerate(pool):
        if sentence["start"] >= left:
            break
        # Only an explicit speaker at the beginning of a previous statement.
        m = PERSON_ROLE.match(sentence["text"])
        if not m or m["title"] != title:
            continue
        name = m["person"]
        parts = name.split()
        family = parts[-1] if len(parts) == 2 else name[0]
        if family != surname:
            continue
        anchors.append((name, index, m))
    if len(anchors) != 1:
        return None
    name, index, match = anchors[-1]
    anchor = pool[index]
    pairs, safe = quote_ranges(anchor["text"])
    if (
        not pairs
        or safe != len(anchor["text"])
        or pairs[0][0] != match.end()
        or not END.fullmatch(anchor["text"][pairs[-1][1] :])
        or any(
            not JOIN.fullmatch(anchor["text"][end:start])
            for (_, end), (start, _) in itertools.pairwise(pairs)
        )
    ):
        return None
    if not all(t.tag == "NNP" for t in morphology().tokenize(name.split()[0])):
        return None
    intervening = [s for s in pool[index + 1 :] if s["start"] < left]
    gap = body[anchor["end"] : left]
    if (
        left - anchor["start"] >= MAX_CONTEXT
        or len(intervening) > 1
        or re.search(r"\n\s*\n", body[anchor["start"] : left])
        or re.search(
            TITLE
            + r"|[“”‘’'\"◇◆]|(?:그|그녀|다른 사람)는|(?:말|주장|반박|발표|제안|언급|전)했다",
            gap,
        )
    ):
        return None
    if has_named_subject(gap):
        return None
    return anchor["start"] + match.start("person"), anchor["start"] + match.end("title")


def excerpt(body, pool, ranges, sentence):
    start, end = sentence["start"], sentence["end"]
    overlap = [i for i, (a, b) in enumerate(ranges) if a < end and b > start]
    if not overlap:
        if match := RELAY.fullmatch(sentence["text"]):
            if (
                re.search(
                    TITLE
                    + r"(?:은|는|이|가)\s|(?:그|그녀|누군가)는\s|대신|대독|인용해|전언",
                    match["claim"],
                )
                or re.search(
                    r"(?:자리|행사|회견|회의|간담회|인터뷰)에서|[‘’「」『』]",
                    match["claim"],
                )
                or has_named_subject(match["claim"])
                or not identified(match["speaker"])
                or re.search(
                    r"라고|다고|말했|밝혔|전했|보도했|[“”]",
                    re.sub(r"(?:이라고|라고|다고)\s*$", "", match["claim"]),
                )
            ):
                return None
            return dict(
                narration(sentence),
                kind="indirect",
                speaker_start=start + match.start("speaker"),
                speaker_end=start + match.end("speaker"),
                source_start=start + match.start("source"),
                source_end=start + match.end("source"),
            )
        if DEPENDENT.search(NOMINAL.sub("명칭", sentence["text"])):
            return None
        return narration(sentence)
    first, last = overlap[0], overlap[-1]
    while first and JOIN.fullmatch(body[ranges[first - 1][1] : ranges[first][0]]):
        first -= 1
    while last + 1 < len(ranges) and JOIN.fullmatch(
        body[ranges[last][1] : ranges[last + 1][0]]
    ):
        last += 1
    if any(
        not JOIN.fullmatch(body[ranges[i][1] : ranges[i + 1][0]])
        for i in range(first, last)
    ):
        return None
    a, b = ranges[first][0], ranges[last][1]
    left = next(s["start"] for s in pool if s["start"] <= a < s["end"])
    prefix = body[left:a]
    # A quoted subheading before an equals sign is not attributed speech.
    if first == last and prefix.strip() in {"◇", "◆"} and body[b:end].startswith("="):
        rest = body[b + 1 : end]
        subject = SUBJECT.match(rest)
        if (
            subject
            and identified(subject["speaker"])
            and not DEPENDENT.search(rest)
            and rest.endswith(("내다봤다.", "전망했다.", "예상했다."))
        ):
            return narration(sentence, b + 1)
    minutes = MINUTES.fullmatch(prefix)
    if minutes and re.search(
        r"(?:은|는|이|가)\s|대신|전언|인용|반박", prefix[minutes.end("speaker") + 2 :]
    ):
        minutes = None
    before = SUBJECT.match(prefix)
    suffix = body[b:]
    after = re.match(r"\s+", suffix)
    if minutes and (verb := END.match(suffix)):
        speaker, offset = minutes, left
        lo, hi, reporting_start = left, b + verb.end(), b
    elif (
        before
        and ADVERB.fullmatch(prefix[before.end() :])
        and (verb := END.match(suffix))
    ):
        speaker = before
        offset = left
        lo, hi = left, b + verb.end()
        reporting_start = b
    elif (
        not prefix.strip()
        and after
        and after.group().count("\n") < 2
        and (speaker := SUBJECT.match(suffix, after.end()))
    ):
        tail = POST.match(suffix, speaker.end())
        if (
            not tail
            or not POST_DETAIL.fullmatch(tail["detail"])
            or re.search(
                r"(?:은|는|이|가)\s|않|아니|대신|반박|부인|인용|대독|전언|전달|다른|거짓|상반|엇갈|대조|[‘’「」]",
                tail["detail"],
            )
        ):
            return None
        offset = b
        lo, hi = a, b + tail.end()
        reporting_start = offset + speaker.start("speaker")
    else:
        return None
    identity = (
        prior_identity(body, pool, left, speaker["speaker"])
        if before is speaker
        else None
    )
    if (
        (not minutes and not identity and not identified(speaker["speaker"]))
        or (not minutes and speaker["other"] and not identified(speaker["other"]))
        or hi - (identity[0] if identity else lo) > MAX_CONTEXT
    ):
        return None
    return {
        "id": sentence["id"],
        "kind": "speech",
        "start": a,
        "end": b,
        "context_start": identity[0] if identity else lo,
        "context_end": hi,
        **(
            {
                "alias_start": offset + speaker.start("speaker"),
                "alias_end": offset + speaker.end("speaker"),
            }
            if identity
            else {}
        ),
        "speaker_start": identity[0] if identity else offset + speaker.start("speaker"),
        "speaker_end": identity[1] if identity else offset + speaker.end("speaker"),
        "reporting_start": reporting_start,
        **(
            {
                "source_start": left + minutes.start("source"),
                "source_end": left + minutes.end("source"),
            }
            if minutes
            else {}
        ),
    }


def ambiguous_ranges(body, paired):
    # Secondary delimiters can occur inside valid double-quoted speech. Those
    # belong to the complete outer speech. Everywhere else abstain on scope.
    masked = list(body)
    for a, b in list(paired or ()) + [m.span() for m in NOMINAL.finditer(body)]:
        masked[a:b] = " " * (b - a)
    result = []
    stack = []
    pairs = {"‘": "’", "「": "」", "『": "』"}
    for mark in OTHER_MARK.finditer("".join(masked)):
        ch = mark.group()
        if stack and ch == stack[-1][0]:
            _, a = stack.pop()
            if not stack:
                result.append((a, mark.end()))
        elif ch in pairs or (
            ch == "'" and not CLOSING_PARTICLE.match(body, mark.end())
        ):
            stack.append((pairs.get(ch, ch), mark.start()))
        else:
            start = (
                stack[0][1]
                if stack
                else last_reporting_boundary(body, paired, mark.start())
            )
            return result + [(start, len(body))]
    if stack:
        result.append((stack[0][1], len(body)))
    return result


def select_excerpts(body, pool, ids):
    ranges, safe_end = quote_ranges(body)
    uncertain = ambiguous_ranges(
        body[:safe_end], [(a, b) for a, b in ranges if b <= safe_end]
    )
    if safe_end < len(body):
        uncertain.append((safe_end, len(body)))
    kept = []
    for i in ids:
        if any(
            a < pool[i - 1]["end"] and b > pool[i - 1]["start"] for a, b in uncertain
        ):
            continue
        item = excerpt(body, pool, ranges, pool[i - 1])
        if item and any(
            a < item["context_end"] and b > item["context_start"] for a, b in uncertain
        ):
            continue
        if item and not any(
            (item["start"], item["end"]) == (q["start"], q["end"]) for q in kept
        ):
            kept.append(item)
    return kept


def display_excerpt(body, item):
    """Both the model and the reviewer see these exact original strings."""
    text = body[item["start"] : item["end"]]
    context = body[item["context_start"] : item["context_end"]]
    source = (
        {"보도 또는 기록 출처": body[item["source_start"] : item["source_end"]]}
        if "source_start" in item
        else {}
    )
    if item["kind"] == "indirect":
        return {
            "화자": body[item["speaker_start"] : item["speaker_end"]],
            **source,
            "간접 보도 원문": text,
            "연속 원문": context,
        }
    if item["kind"] == "speech":
        return {
            "화자": body[item["speaker_start"] : item["speaker_end"]],
            **source,
            **(
                {"발언 문장의 표기": body[item["alias_start"] : item["alias_end"]]}
                if "alias_start" in item
                else {}
            ),
            "발언": text,
            "전달 표현": body[item["reporting_start"] : item["context_end"]].strip(),
            "연속 원문": context,
        }
    return {"본문 서술": text}
