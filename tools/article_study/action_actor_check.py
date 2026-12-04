"""Research-only check of the named actor of a selected support citation.

All offsets are Python Unicode offsets in the original article. A mismatch vetoes
that support attribution. It says nothing about whether the headline is false.
"""

import itertools
import re
from functools import lru_cache

from clue.attribution import morphology, nominal_identity
from clue.citation import parts_of
from clue.citation_roles import event_periods
from clue.core import digest, sentences
from clue.financial_citation import ISSUER

VERSION = "action-actor-first-support-v1"
LEGAL = r"(?:주식회사\s*|㈜\s*|\(주\)\s*)"
WORD = r"[가-힣A-Za-z0-9&]+"
ALIAS = rf"\(\s*(?:(?:이하|약칭)\s*[:：]?\s*['‘“\"]?{WORD}['’”\"]?|[A-Z][A-Z0-9&]{{1,12}})\s*\)"
NAME = rf"(?:{LEGAL})?{WORD}(?:(?:{ALIAS})|(?:\s*(?:㈜|\(주\))))?"
ANTECEDENT = re.compile(r"(?:이|그|해당)\s*(?:회사|기업|은행|증권사|기관|업체|그룹)$")
BOARD = re.compile(r"\s*이사회$")
JOIN = r"(?:[·ㆍ&＆–-]\s*|(?:와|과)\s+|\s+및\s+)"
GROUP = re.compile(rf"(?<![가-힣A-Za-z0-9]){NAME}(?:{JOIN}{NAME})*(?:\s+이사회)?$")
SPLIT_GROUP = re.compile(JOIN)
LEGAL_RE = re.compile(LEGAL)
CORP_SUFFIX = re.compile(
    rf"(?:{ISSUER}|{WORD}(?:조선|물류|모빌리티|솔루션|홀딩스|파트너스|캐피탈|공제회|금고|공사|공단|협회|위원회|운용|카드|페이|자동차|에너지)|[A-Za-z0-9]+사)"
)
GLOSS = re.compile(
    rf"(?P<long>(?:{LEGAL})?{WORD}(?:㈜|\(주\))?)\(\s*(?:(?P<explicit>이하|약칭)\s*[:：]?\s*)?['‘“\"]?(?P<short>{WORD})['’”\"]?\s*\)"
)


def vocabulary(text):
    return frozenset(text.split())


GENERIC = vocabulary(
    "회사 기업 업체 기관 그룹 이사회 주최 측 당사 양사 계열사 모회사 자회사 투자자 고객 주주 증권사 "
    "정부 관계자 업계 은행 연구원 애널리스트 기자 회장 대표 주식회사 공동 계좌 주식 지분 대상 혜택 상품 시장 전망 실적 당국"
)
ACTIONS = {
    **dict.fromkeys(("실시", "개최", "진행"), "행사시행"),
    **{
        word: word
        for word in vocabulary(
            "인수 인계 인도 매각 매입 매수 매도 발행 상환 출자 투자 대출 공급 체결 승인 의결 도입 개설 출시 지급 제공 "
            "중단 철회 부인 동의 인상 인하 공모 수주 발표 공시 공개 발주 증설 건설 개발 생산 판매 운영 지원 분할 합병 "
            "해지 선임 폐지 취득 처분"
        )
    },
}
# Objects such as '행사' alone cannot identify which company's event is meant.
WEAK = (
    GENERIC
    | set(ACTIONS)
    | vocabulary(
        "등 신규 신형 새 규모 일 월 년 분기 최근 올해 이번 작년 총 전날 거래 계약 안건 계획 방안 행사 이벤트 프로모션 "
        "기념 시작 실시 진행 예정 사실 결정 사업 서비스 제품 출시 이유 대해 관련 앞서 이후 통한 지난 이날 오전 오후 "
        "공동 공동으로 처음 단독 의결 이달 해당 지원 대상자 지급 혜택 원 억 조 퍼센트 채권 상품 내용 분야 부문 부품 모듈 기업 업체 종류 방식"
    )
)
NOMINAL = {"NNG", "NNP", "SL", "SN", "XR"}
INACTIVE = re.compile(
    r"^(?:되|됐|될|당|대상)|^\s*(?:예상|전망|가능성|대상|보도|소식|설에|여부|수혜)"
)
HYPOTHETICAL = re.compile(
    r"^(?:할지|한다면|하면|하는지|하도록|하게끔|하라고|할\s*(?:경우|것|가능성)|할\s*수\s*있|되지|하지\s*(?:않|못))"
)
NUMERIC = re.compile(r"\d[\d,.]*\s*(?:%|퍼센트|조\s*원|억\s*원|만\s*원)")
ACTION_NOMINAL = re.compile(
    r"^(?:을|를)?\s*(?:의결|승인|검토|부인|전망|제안|요청|촉구)"
)
CLAUSE = re.compile(r"(?:[;；]|(?:지만|반면|그러나|반대로)\s+)")


@lru_cache(maxsize=1024)
def tokens(text):
    return tuple(morphology().tokenize(text))


def span(source, sentence_id, origin, text, start, end):
    return {
        "source": source,
        "sentence_id": sentence_id,
        "start": origin + start,
        "end": origin + end,
        "text": text[start:end],
    }


def clean_name(value):
    return re.sub(r"\s+", "", LEGAL_RE.sub("", re.sub(ALIAS, "", value))).casefold()


def named(value):
    label = clean_name(value)
    if len(label) < 2 or label in GENERIC or label in WEAK:
        return False
    original = re.sub(ALIAS, "", LEGAL_RE.sub("", value)).strip()
    return bool(
        LEGAL_RE.search(value)
        or CORP_SUFFIX.fullmatch(original)
        or re.fullmatch(r"[A-Z][A-Z0-9&]{1,20}", original)
        or (
            nominal_identity(original) and any(t.tag == "NNP" for t in tokens(original))
        )
    )


def aliases(pool):
    """Record the exact, article-local introduction of any expanded name."""
    found = {}
    witnesses = []
    for row in pool:
        for m in GLOSS.finditer(row["text"]):
            long, short = m["long"], m["short"]
            if not named(long) or not (
                m["explicit"] or re.fullmatch(r"[A-Z][A-Z0-9&]+", short)
            ):
                continue
            found.setdefault(clean_name(short), set()).add(clean_name(long))
            witnesses.append(
                dict(
                    span("body", row["id"], row["start"], row["text"], *m.span()),
                    long=clean_name(long),
                    short=clean_name(short),
                )
            )
    identities = {k: next(iter(v)) if len(v) == 1 else None for k, v in found.items()}
    return identities, witnesses


def subject_at(s, stop, minimum=0):
    """Use the nominal phrase immediately preceding a subject-marking particle."""
    prefix = s[minimum:stop]
    if m := ANTECEDENT.search(prefix):
        return {
            "pronoun": (minimum + m.start(), stop),
            "names": [],
            "end": stop,
            "scope": (minimum + m.start(), stop),
        }
    if not (m := GROUP.search(prefix)):
        return None
    start = minimum + m.start()
    group = BOARD.sub("", m.group())
    names = []
    pos = 0
    for cut in [*SPLIT_GROUP.finditer(group), None]:
        end = cut.start() if cut else len(group)
        name = group[pos:end].strip()
        if not named(name):
            return None
        left = group.index(name, pos)
        names.append((start + left, start + left + len(name)))
        pos = cut.end() if cut else end
    return {"names": names, "end": stop, "pronoun": None, "scope": (start, stop)}


def subject(s, upto, headline):
    # Restrict binding to the same side of an adversative or a quotation mark.
    cuts = list(CLAUSE.finditer(s[:upto]))
    lower = cuts[-1].end() if cuts else 0
    marks = list(re.finditer(r'["“”「」]', s[lower:upto]))
    if marks:
        lower += marks[-1].end()
    ts = tokens(s)
    for t in reversed(ts):
        if not lower <= t.start < upto or t.tag not in {"JKS", "JX"}:
            continue
        if t.form not in {"은", "는", "이", "가", "도"}:
            continue
        candidate = subject_at(s, t.start, lower)
        # In "A는 B가 설계한 상품을 출시", the embedded B is the designer.
        # Do not let a relative-clause subject bind the later verb.
        if (
            candidate
            and any(
                v.tag in {"JKS", "JX"} and v.form in {"은", "는", "이", "가"}
                for v in ts
                if lower <= v.start < t.start
            )
            and any(v.tag == "ETM" for v in ts if t.start < v.start < upto)
        ):
            return None
        if candidate or t.form != "도":
            return candidate
    if headline:
        comma = re.search(r"[,，:：]", s[lower:upto])
        if comma:
            return subject_at(s, lower + comma.start(), lower)
        first = GROUP_FROM_START.match(s[lower:upto])
        if first and first.end() < upto - lower:
            return subject_at(s, lower + first.end(), lower)
    return None


GROUP_FROM_START = re.compile(rf"(?:{NAME})(?:{JOIN}{NAME})*(?=\s)")


def action_frames(text, headline=False):
    """Bind an active finite predicate, or the terminal nominal headline action."""
    out = []
    ts = tokens(text)
    for i, tok in enumerate(ts):
        if tok.form not in ACTIONS:
            continue
        end = tok.start + tok.len
        tail = text[end:]
        if (
            INACTIVE.search(tail)
            or HYPOTHETICAL.search(tail)
            or ACTION_NOMINAL.search(tail)
        ):
            continue
        active = (
            i + 1 < len(ts)
            and ts[i + 1].form == "하"
            and ts[i + 1].tag in {"XSV", "VV"}
        )
        terminal_headline = headline and not tail.strip(" .!?…’”'\")")
        # Active nominal shorthand in finance news, e.g. 인수키로 했다.
        if not (
            active or terminal_headline or re.match(r"^키로\s+(?:했|결정|합의)", tail)
        ):
            continue
        if active and re.match(r"^하[는ㄴ]\s+(?:주체|기업|기관|경우|사람)", tail):
            continue
        if re.match(r"^하는\s+", tail) and not re.match(r"^하는\s+계약을\s+체결", tail):
            continue
        # An active role must not be inferred from a noun in a quotation or hypothetical.
        actor = subject(text, tok.start, headline)
        if actor:
            out.append(
                {
                    "predicate": ACTIONS[tok.form],
                    "action": (tok.start, end),
                    "actor": actor,
                }
            )
    return out


def comparison_terms(line, frame, source, aka):
    text = line["text"]
    start, end = frame["actor"]["end"], frame["action"][0]
    # A different completed clause may have introduced a different object.
    cuts = [
        t
        for t in tokens(text)
        if start <= t.start < end
        and t.tag == "EC"
        and t.form in {"고", "며", "으며", "지만", "는데", "다가"}
    ]
    left = cuts[-1].start + cuts[-1].len if cuts else start

    def extract(left):
        anchors = {}
        for t in tokens(text[left:end]):
            if t.tag == "JKO":
                target = subject_at(text, left + t.start, left)
                if target:
                    for a, b in target["names"]:
                        name = text[a:b]
                        if (
                            CORP_SUFFIX.fullmatch(name)
                            or LEGAL_RE.search(name)
                            or re.fullmatch(r"[A-Z][A-Z0-9&]+", name)
                        ):
                            key = aka.get(clean_name(name), clean_name(name))
                            if key:
                                anchors.setdefault(
                                    key,
                                    span(source, line["id"], line["start"], text, a, b),
                                )["direct_object"] = True
            if t.tag not in NOMINAL or t.tag == "SN" or t.form in WEAK:
                continue
            term = t.form.casefold()
            # A productive Korean product-type suffix can be split or attached by Kiwi.
            term = term[:-1] if len(term) > 2 and term.endswith("형") else term
            if len(term) < 2 and t.tag != "SL":
                continue
            key = aka.get(term, term)
            if key:
                anchors.setdefault(
                    key,
                    span(
                        source,
                        line["id"],
                        line["start"],
                        text,
                        left + t.start,
                        left + t.start + t.len,
                    ),
                )
        return anchors

    anchors = extract(left)
    # A launch immediately coordinated with its generic event is a single promotion
    # only in this explicit syntax. A second named product blocks the carryover.
    if not anchors and cuts and frame["predicate"] == "행사시행":
        previous = text[start:left].rstrip()
        if re.search(r"(?:출시|개설)(?:하고|하며)$", previous) and re.search(
            r"(?:행사|이벤트|프로모션)", text[left:end]
        ):
            anchors = extract(start)
    excerpt = text[left:end]
    quantities = {
        re.sub(r"[ ,]", "", q).replace("퍼센트", "%") for q in NUMERIC.findall(excerpt)
    }
    object_types = {
        t.form
        for t in tokens(excerpt)
        if t.form
        in {
            "모듈",
            "채권",
            "계좌",
            "지분",
            "장비",
            "펀드",
            "대출",
            "보험",
            "차량",
            "부품",
            "계약",
        }
    }
    return anchors, quantities, event_periods(excerpt), object_types


def actor_record(frame, line, source, aka):
    result = []
    for ab in frame["actor"]["names"]:
        witness = span(source, line["id"], line["start"], line["text"], *ab)
        key = clean_name(witness["text"])
        result.append(dict(witness, identity=aka.get(key, key)))
    return result


def immediate_actor(pool, current):
    """A singular demonstrative is usable only after one unambiguous named actor."""
    if current["id"] <= 1:
        return None
    prev = pool[current["id"] - 2]
    if "\n\n" in current.get("leading_gap", ""):
        return None
    text = prev["text"]
    if re.search(r'["“”「」]', text):
        return None
    marks = [
        t
        for t in tokens(text)
        if t.tag in {"JX", "JKS"} and t.form in {"은", "는", "가", "이"}
    ]
    if len(marks) != 1:
        return None
    actor = subject_at(text, marks[0].start)
    if not actor or len(actor["names"]) != 1:
        return None
    if any(
        named(m[0])
        for m in re.finditer(WORD, text[marks[0].start + marks[0].len :])
        if CORP_SUFFIX.fullmatch(m[0]) or re.fullmatch(r"[A-Z][A-Z0-9&]+", m[0])
    ):
        return None
    # An explicitly marked second organization (including an object or beneficiary)
    # destroys uniqueness even when it uses a different grammatical case.
    for t in tokens(text):
        if (
            t.start > marks[0].start
            and t.tag in {"JKO", "JKB", "JKG", "JC"}
            and subject_at(text, t.start)
        ):
            return None
    return prev, actor


def compare(frame, head, other, row, pool, aka):
    ref = other["actor"]
    title_names = actor_record(frame, head, "title", aka)
    src_names = actor_record(other, row, "body", aka)
    context, pronoun = [], None
    if ref["pronoun"]:
        pronoun = span("body", row["id"], row["start"], row["text"], *ref["pronoun"])
        resolved = immediate_actor(pool, row)
        if resolved:
            previous, previous_actor = resolved
            src_names = actor_record({"actor": previous_actor}, previous, "body", aka)
            context = [previous["id"]]
    anchors_t, qty_t, when_t, types_t = comparison_terms(head, frame, "title", aka)
    anchors_s, qty_s, when_s, types_s = comparison_terms(row, other, "body", aka)
    title_ids = {n["identity"] for n in title_names}
    source_ids = {n["identity"] for n in src_names}
    title_object, source_object = set(anchors_t), set(anchors_s)
    shared = title_object & source_object
    # Exact reversed, named buyer and acquisition target constitutes a role reversal.
    reversed_roles = (
        frame["predicate"] in {"인수", "매입", "매수", "취득"}
        and any(v.get("direct_object") and k in title_ids for k, v in anchors_s.items())
        and any(
            v.get("direct_object") and k in source_ids for k, v in anchors_t.items()
        )
    )
    partial_name = any(
        (a["identity"] in b["identity"] or b["identity"] in a["identity"])
        and a["identity"] != b["identity"]
        and not LEGAL_RE.search(
            min((a, b), key=lambda item: len(item["identity"]))["text"]
        )
        for a in title_names
        for b in src_names
        if a["identity"]
        and b["identity"]
        and a["identity"] not in source_ids
        and b["identity"] not in title_ids
    )
    common = bool(title_object) and title_object <= source_object and types_t <= types_s
    title_scope = span(
        "title", 0, head["start"], head["text"], *frame["actor"]["scope"]
    )
    source_scope = span("body", row["id"], row["start"], row["text"], *ref["scope"])

    def explicit_entity(item):
        value = LEGAL_RE.sub("", re.sub(ALIAS, "", item["text"])).strip()
        return bool(
            LEGAL_RE.search(item["text"])
            or CORP_SUFFIX.fullmatch(value)
            or re.fullmatch(r"[A-Z][A-Z0-9&]+", value)
            or clean_name(item["text"]) in aka
        )

    unmatched_names = [n for n in title_names if n["identity"] not in source_ids]
    unmatched_names += [n for n in src_names if n["identity"] not in title_ids]

    if not src_names:
        status, why = "unresolved", "actor_antecedent_not_unique"
    elif None in title_ids | source_ids:
        status, why = "unresolved", "ambiguous_explicit_alias"
    elif frame["predicate"] in {"의결", "승인"} and bool(
        BOARD.search(title_scope["text"])
    ) != bool(BOARD.search(source_scope["text"])):
        status, why = "unresolved", "board_and_company_decision_role_not_distinguished"
    elif (qty_t and not qty_t <= qty_s) or (
        when_t and when_s and when_t.isdisjoint(when_s)
    ):
        status, why = "unresolved", "different_or_unverified_quantity_or_period"
    elif not (common or reversed_roles):
        status, why = "unresolved", "same_action_without_identified_common_object"
    elif partial_name:
        status, why = "unresolved", "partial_corporate_name_without_identity"
    elif title_ids <= source_ids:
        status, why = "matched", "named_actor_on_same_action_and_object"
    elif source_ids < title_ids:
        status, why = "unresolved", "additional_joint_actor_unverified"
    elif not all(explicit_entity(n) for n in unmatched_names):
        status, why = "unresolved", "distinct_name_but_entity_type_unclear"
    else:
        status, why = (
            "mismatch",
            (
                "buyer_target_reversed"
                if reversed_roles
                else "different_named_actor_on_same_action_and_object"
            ),
        )
    return {
        "status": status,
        "reason": why,
        "sentence_id": row["id"],
        "title_actors": title_names,
        "source_actors": src_names,
        "title_action": span("title", 0, head["start"], head["text"], *frame["action"]),
        "source_action": span(
            "body", row["id"], row["start"], row["text"], *other["action"]
        ),
        "title_actor_scope": title_scope,
        "source_actor_scope": source_scope,
        "pronoun": pronoun,
        "context_only_sentence_ids": context,
        "common_object_terms": sorted(shared),
        "title_object_spans": list(anchors_t.values()),
        "source_object_spans": list(anchors_s.values()),
    }


def check_actors(article, links):
    """Check only the named performer of a comparable investment-related action.

    A separate matched support retains a claim. A mixture of unresolved and
    mismatched evidence also defers to step 5. Counter evidence, unselected
    sentences, article truth, and completeness of the claim are not assessed.
    """
    pool = sentences(article["body"])
    for previous, current in itertools.pairwise(pool):
        current["leading_gap"] = article["body"][previous["end"] : current["start"]]
    aka, alias_witnesses = aliases(pool)
    parts = parts_of(article["title"])
    if not isinstance(links, list) or any(
        not isinstance(x, dict) or type(x.get("part")) is not int for x in links
    ):
        raise ValueError("invalid_claim_links")
    by_part = {x["part"]: x for x in links}
    if len(by_part) != len(links) or not set(by_part) <= set(range(1, len(parts) + 1)):
        raise ValueError("invalid_claim_parts")
    claims = []
    for part_id, part in enumerate(parts, 1):
        link = by_part.get(part_id, {})
        chosen = link.get("support", [])
        if (
            not isinstance(chosen, list)
            or any(type(n) is not int or not 1 <= n <= len(pool) for n in chosen)
            or len(chosen) != len(set(chosen))
        ):
            raise ValueError("invalid_support_sentence")
        head = {"text": part["claim"], "start": part["start"], "id": 0}
        frames = action_frames(head["text"], True)
        witnesses = []
        for n in chosen:
            row = pool[n - 1]
            candidates = [
                (f, s)
                for f in frames
                for s in action_frames(row["text"])
                if f["predicate"] == s["predicate"]
            ]
            witnesses.extend(compare(f, head, s, row, pool, aka) for f, s in candidates)
            if not candidates:
                witnesses.append(
                    {
                        "sentence_id": n,
                        "status": "unresolved",
                        "reason": "no_bound_common_action",
                        "title_actors": [],
                        "source_actors": [],
                        "context_only_sentence_ids": [],
                    }
                )
        statuses = {w["status"] for w in witnesses}
        if not frames:
            status, why = "not_applicable", "no_explicit_headline_actor_action"
        elif not chosen:
            status, why = "not_applicable", "no_selected_support"
        elif len(frames) != 1:
            status, why = "unresolved", "multiple_headline_actions"
        elif "matched" in statuses:
            status, why = "matched", "selected_support_with_same_actor"
        elif statuses == {"mismatch"}:
            status, why = "mismatch", "all_comparable_support_names_different_actor"
        else:
            status, why = "unresolved", "insufficient_or_mixed_actor_evidence"
        for w in witnesses:
            src = pool[w["sentence_id"] - 1]
            w["selected_sentence_span"] = span(
                "body", src["id"], src["start"], src["text"], 0, len(src["text"])
            )
        title_frames = [
            {
                "actors": actor_record(f, head, "title", aka),
                "action": span("title", 0, head["start"], head["text"], *f["action"]),
            }
            for f in frames
        ]
        claims.append(
            {
                "part": part_id,
                "status": status,
                "reason": why,
                "witnesses": witnesses,
                "title_span": span(
                    "title", 0, head["start"], head["text"], 0, len(head["text"])
                ),
                "title_frames": title_frames,
                "selected_support_ids": list(chosen),
            }
        )
    return {
        "version": VERSION,
        "article_hash": digest(article),
        "article_alias_definitions": alias_witnesses,
        "decision": "hold"
        if any(c["status"] == "mismatch" for c in claims)
        else "retain",
        "claims": claims,
    }
