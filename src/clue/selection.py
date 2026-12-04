"""Conservative, bounded support recovery after a failed extractive selection."""

from functools import lru_cache
from itertools import combinations
from time import perf_counter
import re

from .citation import (
    HEAD,
    VERSION,
    fixed_record,
    inspect_record,
    support_gaps,
    parts_of,
    checked_scores,
    supported,
)
from .citation_witness import joint_witnesses, model_claim, rate_witness
from .core import REASONS, sentences

MAX_PROPOSALS = 4
MAX_ORIGINAL_RECHECK = 8
RECOVERY_SCORE = 0.95


def overlap(a, b):
    def grams(text):
        s = "".join(re.findall(r"[가-힣A-Za-z0-9]+", text.casefold()))
        return {s[i : i + 2] for i in range(len(s) - 1)}

    left, right = grams(a), grams(b)
    return len(left & right) / max(len(left), 1)


MAX_NOMINATIONS = 32


SELECTION_VERSION = "minimal-reselection-v3"
# A conservative veto for a qualification that would disappear with its sentence.
# Repetition of an entire sentence cannot introduce a new scope.
CAVEAT = re.compile(
    r"(?:^|\s)단[, ]|다만|하지만|그러나|반면|예외|제외|(?:경우|때)에?만|(?:에|에게|에서|까지|부터)만|"
    r"(?:[가-힣A-Za-z0-9]만|경우에(?:는)?|에\s*한(?:함|해|한)|이내|한도)(?=[\s,.]|$)|"
    r"(?:^|\s)(?:안|못)\s+|(?:해야|해야만)\s*(?:한다|가능|참여|이용)|"
    r"한해|한해서|한정|조건부|전제|따라\s*(?:달라|결정)|신청해야|못했|못하|않|아니|아닌|"
    r"없(?:다|었|다고)|사실무근|허위|오보|부인|철회|취소|미정|미확정|미승인|불확실|"
    r"예정|가정|계획|검토|추정|전망|시범|잠정|한시|유예|불가|"
    r"(?:부터|까지)(?:\s|[.,]|$)|(?:만|라면)\s*(?:가능|허용|해당)|(?:경우|때)에?\s*(?:가능|적용)"
)
PERIOD = re.compile(
    r"(?<!\d)(?:19|20)\d{2}(?=\s*년|\s|$)|\d+\s*(?:개월|분기|월|일)(?=[\s.,]|$)|지난해|올해|내년|지난달|이달|내달|상반기|하반기"
)


# A percentage explicitly attached to a named constituent's share price is
# not a bound on a separately named market/index. Other bounds remain vetoes.
EQUITY_BOUND = re.compile(
    r"(?P<company>[가-힣A-Za-z0-9]+)\s+주가(?:가|는|도)\s+"
    r"(?:[^,;.!?%]{1,35}\s+)?\d+(?:\.\d+)?%\s*(?:이상|이하|미만|초과)\s*"
    r"(?:올랐|내렸|하락했|상승했)(?:다|고)[.!]?"
)


# For access/eligibility, absence of a negative word is insufficient. Only
# drop a simple restatement of the beneficiary explicitly named by the keeper.
PARTICIPATION = re.compile(
    r"접수\s*대상|신청|첨부|등록|동의서|증빙|자격|수강생|참가자|참여자|"
    r"참석|(?:참여|참가)(?:할|하|해|가\s*가능)|이용자|대상(?:자|은|는|이|을|으로)|국한|요건|자격증|전제조건|"
    r"(?:하|되|이|라|으)면.{0,55}(?:수\s*있|가능|받|이용|허용|제공|적용)"
)
SIMPLE_TARGET = re.compile(
    r"(?P<event>[가-힣A-Za-z0-9]{2,30}?)(?:의)?\s+"
    r"(?:신청\s*|참가\s*|참여\s*|접수\s*)?대상(?:자)?(?:은|는)\s*"
    r"(?P<group>[가-힣A-Za-z0-9]{2,18}?)(?:이다|다)[.!]?"
)


def repeats_eligibility(text, retained, headline):
    # An eligibility headline requires affirmative evidence of redundancy.
    # A novel sentence cannot disappear simply because no marker recognized it.
    if (
        not re.search(r"대상|자격|참가자|참여자|대상층", headline)
        and not PARTICIPATION.search(text)
        and not re.search(r"해야.{0,60}수\s*있", text)
    ):
        return True
    field = SIMPLE_TARGET.fullmatch(text.strip())
    if not field:
        return False
    group, event = map(re.escape, (field["group"], field["event"]))
    # Both arguments belong to a single syntactic phrase, in either order.
    same = (
        r"(?<!\w)(?:"
        + group
        + r"(?:을|를)?\s*대상(?:으로(?:\s*(?:한|하는))?|의)?\s+"
        + event
        + r"(?=[을를은는이가의에\s.!]|$)|"
        + event
        + r"(?:의)?\s+(?:접수\s*)?대상(?:자)?(?:은|는)\s*"
        + group
        + r"(?:이다|다)(?=[.!\s]|$))"
    )
    return any(re.search(same, s) for s in retained)


def safe_removal(article, original, keep, pool, score, log):
    """Every recovery exit must account for all the support it drops."""
    removed = sorted(set(original["support"]) - set(keep))
    retained = [pool[n - 1]["text"] for n in keep]
    for n in removed:
        text = pool[n - 1]["text"]
        if text in retained:
            continue
        detail = {"sentence": n}
        log.setdefault("removed_checks", []).append(detail)
        if not repeats_eligibility(text, retained, article["title"]):
            detail.update(
                reason="removed_scope_or_exception", basis="eligibility_not_repeated"
            )
            return False
        match = CAVEAT.search(text)
        headline_periods = set(PERIOD.findall(article["title"]))
        extra_period = (
            set(PERIOD.findall(text))
            - set(PERIOD.findall(" ".join(retained)))
            - headline_periods
        )
        # A bound on another named group in a later clause does not limit
        # the title (e.g. two sectors have different reported gains). An
        # unassigned bound or a clause sharing the title topic still vetoes.
        bound = False
        for pos, clause in enumerate(re.split(r",\s+|[;]", text)):
            if not re.search(r"최대|최소|이상|이하|미만|초과", clause):
                continue
            stock = EQUITY_BOUND.fullmatch(clause.strip())
            if (
                stock
                and re.search(r"증시|주가지수|종합지수|시장지수", article["title"])
                and stock["company"] not in article["title"]
            ):
                continue
            subjects = re.findall(
                r"([가-힣A-Za-z]{2,}?)(?:은|는|가|이|도)(?=\s)", clause
            )
            if (
                pos == 0
                or not subjects
                or clause.lstrip().startswith(("이들", "이는", "해당", "그중", "이 중"))
                or any(n in article["title"] for n in subjects)
                or overlap(article["title"], clause) >= 0.28
            ):
                bound = True
        if (
            match
            or bound
            or (
                extra_period
                and (
                    headline_periods
                    or log["original_reason"] == "joint_scope_unconfirmed"
                )
            )
        ):
            detail["reason"] = "removed_scope_or_exception"
            return False
        votes = checked_scores(score, text, model_claim(article["title"]))
        detail["scores"] = votes
        # A single NLI can mistake e.g. program details for a denial of a
        # proposal. Joint-only repair vetoes two opposing votes. Existing recovery already tests each clause and also vetoes two strong whole-title counter votes.
        if (
            sum(
                (
                    v["contradiction"] > max(v["entailment"], v["neutral"])
                    if log["original_reason"] == "joint_scope_unconfirmed"
                    else v["contradiction"] >= 0.90
                )
                for v in votes.values()
            )
            >= 2
        ):
            detail["reason"] = "removed_counter_indication"
            return False
        detail["reason"] = "no_conflict_detected"
    return True


def minimal_original(article, candidate, pool, score, log, record):
    """A failed joint check permits only an original singleton, never a new search."""
    first = log["original_check"]
    if any(
        g != "relation_between_title_parts_unconfirmed"
        for g in first.get("joint_gaps", [])
    ):
        log["stop"] = "unresolved_relation"
        return candidate, record, log
    if (
        sum(
            v["contradiction"] > max(v["entailment"], v["neutral"])
            for v in record["joint"].values()
        )
        >= 2
    ):
        log["stop"] = "original_joint_contradiction"
        return candidate, record, log
    for n in candidate["support"]:
        start = perf_counter()
        attempt = {"kept": [n], "removed": sorted(set(candidate["support"]) - {n})}
        log.setdefault("subset_checks", []).append(attempt)
        try:
            if not all(n in link["support"] for link in first["coverage"]):
                attempt["reason"] = "missing_original_part"
                continue
            caveat = CAVEAT.search(pool[n - 1]["text"])
            if caveat and caveat[0] not in article["title"]:
                attempt["reason"] = "single_scope_unconfirmed"
                continue
            proposed = dict(candidate, support=[n])
            if not safe_removal(article, candidate, [n], pool, score, log):
                attempt["reason"] = log["removed_checks"][-1]["reason"]
                continue
            rec = fixed_record(article, proposed, score, version=record["version"])
            check = inspect_record(article, proposed, rec)
            if check["reason"]:
                attempt["reason"] = check["reason"]
                continue
            attempt["scores"] = checked_scores(
                score, pool[n - 1]["text"], model_claim(article["title"])
            )
            if not supported(attempt["scores"], "entailment"):
                attempt["reason"] = "single_title_unconfirmed"
                continue
            attempt["reason"] = "complete_original_support"
            log.update(
                status="recovered",
                method="minimal_original",
                kept=[n],
                removed=attempt["removed"],
                added=[],
            )
            return proposed, rec, log
        finally:
            attempt["seconds"] = round(perf_counter() - start, 6)
    log["stop"] = "no_safe_original_subset"
    return candidate, record, log


def compact_evidence(article, candidate, pool, score, log, *, version=VERSION):
    """Prefer a subset already nominated. Look outside it only for an uncovered claim."""
    ids = candidate["support"]
    parts = parts_of(article["title"])
    by_id = {q["id"]: q for q in pool}
    candidates = set(ids)
    covers = {}
    log["compact_checks"] = []
    for index, part in enumerate(parts):
        claim = part["claim"]

        def consider(n, original):
            text = by_id[n]["text"]
            relation = checked_scores(score, text, model_claim(claim))
            log["compact_checks"].append(
                dict(sentence=n, part_start=part["start"], scores=relation)
            )
            opposing = sum(
                v["contradiction"] >= RECOVERY_SCORE for v in relation.values()
            )
            if opposing >= 2 or (opposing and overlap(claim, text) >= 0.45):
                # A conflicting nominated witness cannot silently disappear.
                log["conflicting_id"] = n
                return False
            # Retaining an already validated quote may preserve an original edge.
            prior_edges = log.get("original_check", {}).get("coverage", [])
            established = (
                index < len(prior_edges) and n in prior_edges[index]["support"]
            )
            strong = (
                established
                or max(relation[k]["entailment"] for k in ("ko", "cross")) >= 0.90
            )
            accepted = (
                strong
                and supported(relation, "entailment", recovery=not original)
                and overlap(claim, text) >= (0.28 if original else 0.45)
            )
            if (
                accepted or (original and rate_witness(claim, text))
            ) and not support_gaps(claim, text, version):
                covers.setdefault(n, set()).add(index)
            return True

        for n in ids:
            if not consider(n, True):
                return None
        if not any(index in covered for covered in covers.values()):
            ranked = sorted(
                (q for q in pool if q["id"] not in candidates),
                key=lambda q: (-overlap(claim, q["text"]), q["id"]),
            )
            for q in ranked[:MAX_PROPOSALS]:
                if overlap(claim, q["text"]) >= 0.45:
                    if not consider(q["id"], False):
                        return None

    # Smallest complete set first. Keep original IDs ahead of equally short replacements.
    options = [(n,) for n in covers]
    options.extend(combinations(covers, 2))
    complete = set(range(len(parts)))
    viable = [o for o in options if set().union(*(covers[n] for n in o)) == complete]
    if len(parts) == 1:
        for n in ids:
            if n + 1 in candidates:
                quotes = [dict(by_id[j], kind="support") for j in (n, n + 1)]
                if joint_witnesses(article["title"], quotes):
                    viable.append((n, n + 1))
    viable.sort(
        key=lambda opt: (len(opt), sum(n not in candidates for n in opt), sorted(opt))
    )
    for option in viable[:MAX_PROPOSALS]:
        chosen_ids = sorted(option)
        if chosen_ids == sorted(ids):
            continue
        proposed = dict(candidate, support=chosen_ids)
        novel = not set(option) <= candidates
        rec = fixed_record(article, proposed, score, recovery=novel, version=version)
        if inspect_record(article, proposed, rec)["reason"] is None:
            if not safe_removal(article, candidate, chosen_ids, pool, score, log):
                continue
            log.update(
                status="recovered",
                method="replace_missing" if novel else "compact_original",
                kept=sorted(set(option) & candidates),
                added=sorted(set(option) - candidates),
                removed=sorted(candidates - set(option)),
            )
            return proposed, rec, log
    return None


def choose_evidence(article, candidate, score, *, version=VERSION):
    score = lru_cache(maxsize=48)(score)
    log = {
        "original": candidate,
        "original_reason": None,
        "attempts": [],
        "status": "held",
    }
    record = None
    try:
        record = fixed_record(article, candidate, score, version=version)
        log["original_check"] = inspect_record(article, candidate, record)
        reason = log["original_check"]["reason"]
        if reason is None:
            log["status"] = "original"
            return candidate, record, log
    except ValueError as exc:
        reason = str(exc)
    log["original_reason"] = reason
    if log.get("original_check", {}).get("amount_conflict"):
        log["stop"] = "unresolved_metric_answer"
        return candidate, record, log
    # A counter claim, bad ID or unparseable response cannot be erased by a new support search.
    if (
        not article["local_inference"]
        or not isinstance(candidate, dict)
        or set(candidate) != {"claim", "reason", "support", "counter"}
        or candidate["claim"] != article["title"]
        or candidate["reason"] not in tuple(REASONS)
        or candidate["counter"] != []
        or not isinstance(candidate["support"], list)
        or reason
        not in {
            "no_evidence",
            "invalid_sentence_list",
            "unsupported_title_part",
            "unjustified_quote",
            "joint_scope_unconfirmed",
            "needs_two_support_sentences",
        }
    ):
        return candidate, record, log
    pool = sentences(article["body"])
    ids = candidate["support"]
    if any(type(i) is not int or not 1 <= i <= len(pool) for i in ids) or len(
        ids
    ) != len(set(ids)):
        return candidate, record, log
    if HEAD.fullmatch(article["title"].strip()):
        # A different quarter or issuer in a neighbouring paragraph must not rescue a failed binding.
        return candidate, record, log
    if reason == "joint_scope_unconfirmed":
        try:
            return minimal_original(article, candidate, pool, score, log, record)
        except ValueError as exc:
            log["stop"] = str(exc)
            return candidate, record, log
    if 2 <= len(ids) <= MAX_NOMINATIONS:
        try:
            compact = compact_evidence(
                article, candidate, pool, score, log, version=version
            )
        except ValueError as exc:
            log["stop"] = str(exc)
            return candidate, record, log
        if compact is not None:
            return compact
        if "conflicting_id" in log:
            return candidate, record, log
    if len(ids) > MAX_ORIGINAL_RECHECK:
        log["stop"] = "original_review_budget"
        return candidate, record, log
    selected = set()
    for part in parts_of(article["title"]):
        claim = part["claim"]
        ranked = sorted(
            ((overlap(claim, q["text"]), q) for q in pool),
            key=lambda item: (-item[0], item[1]["id"]),
        )
        choices = []
        shortlist = [(sim, q) for sim, q in ranked[:MAX_PROPOSALS] if sim >= 0.28]
        checked = {q["id"] for _, q in shortlist}
        shortlist.extend(
            (overlap(claim, pool[i - 1]["text"]), pool[i - 1])
            for i in ids
            if i not in checked
        )
        for similarity, q in shortlist:
            try:
                relation = checked_scores(score, q["text"], model_claim(claim))
            except ValueError as exc:
                log["stop"] = str(exc)
                return candidate, record, log
            log["attempts"].append(
                {"id": q["id"], "part_start": part["start"], "scores": relation}
            )
            if max(v["contradiction"] for v in relation.values()) >= RECOVERY_SCORE:
                log["conflicting_id"] = q["id"]
                return candidate, record, log
            if (
                similarity >= 0.45
                and supported(relation, "entailment", recovery=True)
                and not support_gaps(claim, q["text"], version)
            ):
                choices.append((relation["ko"]["entailment"], similarity, -q["id"]))
        if not choices:
            return candidate, record, log
        selected.add(-max(choices)[2])
    if not selected or len(selected) > 2:
        return candidate, record, log
    proposed = dict(candidate, support=sorted(selected))
    try:
        upgraded = fixed_record(
            article, proposed, score, recovery=True, version=version
        )
        verification = inspect_record(article, proposed, upgraded)
        if verification["reason"] is None and not safe_removal(
            article, candidate, sorted(selected), pool, score, log
        ):
            log["stop"] = log["removed_checks"][-1]["reason"]
            return candidate, record, log
    except ValueError as exc:
        log["stop"] = str(exc)
        return candidate, record, log
    if verification["reason"] is not None:
        return candidate, record, log
    log.update(
        status="recovered",
        kept=sorted(selected & set(ids)),
        added=sorted(selected - set(ids)),
        removed=sorted(set(ids) - selected),
    )
    return proposed, upgraded, log
