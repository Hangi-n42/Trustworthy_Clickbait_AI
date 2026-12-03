"""Source-bound claim nominations for reviewer experiments. No reader approval is issued."""

import re

from .citation import checked_scores, model_claim, parts_of, support_gaps, supported
from .citation_roles import DENIAL, OBJECT, checked_role
from .core import digest, sentences, validate_article
from .models import linked_candidate
from .selection import MAX_NOMINATIONS


def claim_audit(article, nominations, score, *, role_check=checked_role):
    validate_article(article)
    if not article["local_inference"]:
        raise ValueError("local_rights_missing")
    parts = parts_of(article["title"])
    linked_candidate(article, parts, nominations, nomination_limit=MAX_NOMINATIONS)
    pool = sentences(article["body"])
    result = []
    for part, row in zip(parts, nominations["links"]):
        claim = part["claim"]
        question = claim.endswith(("?", "？"))
        edges = []
        for role in ("support", "counter"):
            for number in row[role]:
                quote = pool[number - 1]
                # A question has no affirmative truth value. Keep the source
                # answer without asking the NLI models to entail a question.
                if question:
                    reason = "answer_needs_review"
                else:
                    label = "entailment" if role == "support" else "contradiction"
                    try:
                        relation = checked_scores(
                            score, quote["text"], model_claim(claim)
                        )
                        if not supported(relation, label):
                            reason = "meaning_unconfirmed"
                        elif role == "support" and support_gaps(claim, quote["text"]):
                            reason = "claim_conditions_unconfirmed"
                        else:
                            reason = role_check(claim, quote["text"], role, relation)
                    except ValueError as exc:
                        reason = str(exc)
                edge = dict(
                    sentence=number,
                    start=quote["start"],
                    end=quote["end"],
                    role=role,
                    reason=reason,
                )
                if question:
                    # Literal units are navigation aids; the entire quote remains visible.
                    edge["unit_markers"] = list(
                        dict.fromkeys(
                            re.findall(
                                r"(?:주|건|인|가구)당|총액|총량|합계|배당률|수익률",
                                quote["text"],
                            )
                        )
                    )
                edges.append(edge)
        result.append(dict(**part, question=question, edges=edges))
    # Keep every nomination, including unresolved restrictions and dissent. A
    # compound title may require an independent joint check even if all edges pass.
    confirmed = all(
        p["edges"] and all(e["reason"] is None for e in p["edges"]) for p in result
    )
    joint_reason = None
    if confirmed and len(parts) > 1:
        # Contrasting or causally linked clauses need a separate composition proof.
        if any(e["role"] == "counter" for p in result for e in p["edges"]):
            joint_reason = "mixed_claims_need_review"
        else:
            ids = sorted({e["sentence"] for p in result for e in p["edges"]})
            premise = " ".join(pool[n - 1]["text"] for n in ids)
            try:
                joint = checked_scores(score, premise, model_claim(article["title"]))
                if not supported(joint, "entailment", recovery=True):
                    joint_reason = "joint_scope_unconfirmed"
            except ValueError as exc:
                joint_reason = str(exc)
    return dict(
        source_sentences=[
            pool[n - 1]
            for n in sorted({e["sentence"] for p in result for e in p["edges"]})
        ],
        article_hash=digest(article),
        parts=result,
        all_edges_confirmed=confirmed,
        joint_reason=joint_reason,
        complete=confirmed and joint_reason is None,
    )


# Construct a testable positive witness without changing the period, object
# or certainty of the negative claim. Unrecognised forms stay in review.
def positive_witness(claim):
    text = claim.rstrip(" .!?")
    negative_class = re.fullmatch(
        r"(?:아무리 크든 작든 )?(.+?(?:하는|받는|한|받은)) "
        r"(기업|기관|은행|투자자|회사|사업자|가구|조합)(?:은|는|이|가) (?:하나도 |전혀 )?없(다|었다)",
        text,
    )
    if negative_class:
        action, category, tense = negative_class.groups()
        particle = "이" if (ord(category[-1]) - 0xAC00) % 28 else "가"
        return f"{action} {category}{particle} 있{tense}", category
    if text.endswith("하지 않았다"):
        return text.removesuffix("하지 않았다") + "했다", None
    if text.endswith("하지 않는다"):
        return text.removesuffix("하지 않는다") + "한다", None
    return None, None


def contrast_checker(score):
    from .citation_roles import UNCERTAIN, event_actors, event_periods

    def check(claim, quote, kind, scores, *, combined=False):
        gap = checked_role(claim, quote, kind, scores, combined=combined)
        if kind != "counter" or gap not in {
            "counter_predicate_unconfirmed",
            "counter_actor_unconfirmed",
            "explicit_counter_relation_missing",
            "counter_event_unconfirmed",
        }:
            return gap
        witness, category = positive_witness(claim)
        if (
            not witness
            or scores is None
            or event_periods(claim) != event_periods(quote)
        ):
            return gap
        if UNCERTAIN.search(quote) or re.search(
            r"만약|가정|오해|부인|사실무근|인용|제외|[“\"‘]|(?:라면|다면|더라도)", quote
        ):
            return gap
        if not all(v["contradiction"] >= 0.95 for v in scores.values()):
            return gap
        if category:
            targets = OBJECT.findall(witness)
            if not targets or any(word not in quote for word in targets):
                return gap
            # A class mentioned as customer or object cannot witness existence.
            if not re.search(
                r"(?:^|\s)(?:일부\s+|대|중소|중견)?"
                + category
                + r"(?:들)?(?:은|는|이|가)\s",
                quote,
            ):
                return gap
        elif not event_actors(claim) or event_actors(claim) != event_actors(quote):
            return gap
        if support_gaps(witness, quote):
            return gap
        evidence = checked_scores(score, quote, witness)
        if all(v["entailment"] >= 0.95 for v in evidence.values()):
            return None
        # Only an independently asserted final clause may resolve an abstention.
        # Preserve the full premise and require two positive full-premise votes.
        if (
            not category
            or "," not in quote
            or sum(v["entailment"] >= 0.90 for v in evidence.values()) < 2
            or max(v["contradiction"] for v in evidence.values()) >= 0.10
        ):
            return gap
        tail = quote.rsplit(",", 1)[-1].strip()
        prefix = quote[: quote.rfind(",")]
        if DENIAL.search(tail):
            return gap
        if DENIAL.search(prefix):
            # A separately asserted causal reason can explain a negative matrix.
            # A denial scoped over the subordinate proposition cannot do so.
            if not re.search(
                r"기\s*때문(?:이다|입니다|이죠)[.!]?\s*$", tail
            ) or re.search(
                r"거짓|허위|반문|착각|오류|오보|가짜|아니|부정|틀리|틀렸|사칭", prefix
            ):
                return gap
        if not re.match(
            r"(?:때로\s+|일부\s+|가끔\s+)?(?:대|중소|중견)?"
            + category
            + r"(?:들)?(?:은|는|이|가)\s",
            tail,
        ):
            return gap
        if (
            any(w not in tail for w in targets)
            or support_gaps(witness, tail)
            or re.search(
                r"듯|모른|가정|가령|가능|반문|주장|믿|생각|거짓|오류|착각|아니|생겼다면",
                tail,
            )
        ):
            return gap
        clause = checked_scores(score, tail, witness)
        return None if min(v["entailment"] for v in clause.values()) >= 0.90 else gap

    return check


def reviewer_row(article, result, score):
    identity = {
        "case_id": article["case_id"],
        "version": article["version"],
        "article_hash": digest(article),
    }
    if identity["article_hash"] != result.get("article_hash"):
        raise ValueError("article_version_mismatch")
    source = result.get("generation", {}).get("links")
    original = result.get("selection", {}).get("original") or result.get("candidate")
    if not article["local_inference"] or not original or not source:
        return dict(**identity, held="no_permitted_nominations")
    try:
        audit = claim_audit(
            article,
            dict(reason=original["reason"], links=source),
            score,
            role_check=contrast_checker(score),
        )
    except (ValueError, RuntimeError) as exc:
        return dict(**identity, held=str(exc))
    return {**identity, **audit}
