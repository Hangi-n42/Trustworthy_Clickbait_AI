"""Select bounded, role-neutral condition evidence during initial nomination."""

from collections import Counter
from math import log1p

from .citation_roles import event_actors, event_periods
from .citation_scope import PARAGRAPH_BREAK, REFERENCE, topic_terms
from .citation_witness import BOUND, LIMIT, MEASURE
from .core import sentences
from .selection import CAVEAT, PARTICIPATION

MAX_CONDITIONS = 2


def closest_unused(pool, selected, *, allowed=None):
    used = {pool[n - 1]["text"] for n in selected}
    for q in sorted(
        pool, key=lambda q: (min(abs(q["id"] - n) for n in selected), q["id"])
    ):
        if (allowed is None or q["id"] in allowed) and q["text"] not in used:
            used.add(q["text"])
            yield q["id"]


def condition_features(text):
    features = set(event_periods(text))
    for pattern in (CAVEAT, BOUND, LIMIT, MEASURE, PARTICIPATION):
        features.update(m[0].strip() for m in pattern.finditer(text))
    return features


def condition_screen(article, claim, selected, pool):
    """Yield each sentence's first retrieval gate before the two-slot ranking."""
    terms = [topic_terms(q["text"]) for q in pool]
    frequencies = Counter(term for row in terms for term in row)
    anchors = set.union(*(terms[n - 1] for n in selected))
    title = topic_terms(claim)
    if not title & anchors:
        for q in pool:
            yield q["id"], "title_and_seed_disjoint", 0.0, set()
        return
    actors = event_actors(claim)
    known = set.union(*(condition_features(pool[n - 1]["text"]) for n in selected))
    used_text = {pool[n - 1]["text"] for n in selected}
    for i, quote in enumerate(pool):
        text = quote["text"]
        facets = condition_features(text) - known
        if text in used_text:
            yield quote["id"], "already_selected", 0.0, facets
            continue
        if not facets:
            yield quote["id"], "no_new_condition_marker", 0.0, facets
            continue
        subjects = event_actors(text)
        if actors and subjects and actors.isdisjoint(subjects):
            yield quote["id"], "actor_mismatch", 0.0, facets
            continue
        evidence_terms = terms[i]
        if i and REFERENCE.match(text):
            gap = article["body"][pool[i - 1]["end"] : quote["start"]]
            if not PARAGRAPH_BREAK.search(gap):
                evidence_terms = evidence_terms | terms[i - 1]
        shared = evidence_terms & anchors & title
        if not shared:
            yield quote["id"], "no_common_event_word", 0.0, facets
            continue
        relevance = sum(log1p(len(pool) / frequencies[t]) for t in sorted(shared))
        yield quote["id"], "candidate", relevance, facets


def select_initial_conditions(
    article, claim, support, counter, *, pool=None, strategy="mixed"
):
    """Keep original roles and retrieve complementary context before verification."""
    output = dict(
        claim=claim, support=list(support), counter=list(counter), conditions=[]
    )
    selected = set(support) | set(counter)
    if not selected or not article["local_inference"]:
        return output
    if pool is None:
        pool = sentences(article["body"])
    if any(type(n) is not int or not 1 <= n <= len(pool) for n in selected):
        raise ValueError("invalid_sentence_reference")
    if strategy not in {"ranked", "neighbors", "screened-neighbors", "mixed"}:
        raise ValueError("unknown_condition_strategy")
    known = set()
    used_text = {pool[n - 1]["text"] for n in selected}
    candidates = [
        (relevance, number, facets, pool[number - 1]["text"])
        for number, reason, relevance, facets in condition_screen(
            article, claim, selected, pool
        )
        if reason == "candidate"
    ]
    # Prefer a second sentence only if it adds a qualification beyond the first.
    for _, number, facets, text in sorted(
        candidates, key=lambda item: (-item[0], item[1])
    ):
        if facets - known and text not in used_text:
            output["conditions"].append(number)
            known.update(facets)
            used_text.add(text)
            if len(output["conditions"]) == MAX_CONDITIONS:
                break
    ranked = output["conditions"]
    if ranked and strategy != "ranked":
        original_text = {pool[n - 1]["text"] for n in selected}
        allowed = (
            {n for _, n, _, _ in candidates}
            if strategy == "screened-neighbors"
            else None
        )
        ordered = list(closest_unused(pool, selected, allowed=allowed))
        # Reserve one local slot in the mixed arm, with the same total budget.
        preferred = ordered[:1] + ranked + ordered if strategy == "mixed" else ordered
        chosen = []
        for number in preferred:
            text = pool[number - 1]["text"]
            if text not in original_text:
                chosen.append(number)
                original_text.add(text)
                if len(chosen) == len(ranked):
                    break
        output["conditions"] = chosen
    output["conditions"].sort()
    return output


def initial_claim_evidence(article, candidate, generation, *, strategy="mixed"):
    """Use the first role nominations per claim, before verifier or reselection."""
    from .citation import parts_of

    pool = sentences(article["body"])
    links = generation.get("first_links", generation.get("links"))
    if links is None:
        return [
            select_initial_conditions(
                article,
                candidate["claim"],
                candidate["support"],
                candidate["counter"],
                pool=pool,
                strategy=strategy,
            )
        ]
    parts = parts_of(article["title"])
    return [
        dict(
            part=row["part"],
            **select_initial_conditions(
                article,
                parts[row["part"] - 1]["claim"],
                row["support"],
                row["counter"],
                pool=pool,
                strategy=strategy,
            ),
        )
        for row in links
    ]
