"""Source-bound claim nominations for reviewer experiments. No reader approval is issued."""

import re

from .citation import checked_scores, model_claim, parts_of, support_gaps, supported
from .citation_roles import checked_role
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
                label = "entailment" if role == "support" else "contradiction"
                relation = checked_scores(score, quote["text"], model_claim(claim))
                # A question has no affirmative truth value. Keep the exact cited
                # answer under its own heading for the human to resolve its unit.
                if question:
                    reason = "answer_needs_review"
                elif not supported(relation, label):
                    reason = "meaning_unconfirmed"
                elif role == "support" and support_gaps(claim, quote["text"]):
                    reason = "claim_conditions_unconfirmed"
                else:
                    reason = role_check(claim, quote["text"], role, relation)
                edges.append(dict(sentence=number, start=quote["start"], end=quote["end"],
                                  role=role, reason=reason))
        result.append(dict(**part, question=question, edges=edges))
    # Keep every nomination, including unresolved restrictions and dissent. A
    # compound title may require an independent joint check even if all edges pass.
    return dict(article_hash=digest(article), parts=result,
                all_edges_confirmed=all(p["edges"] and all(e["reason"] is None for e in p["edges"])
                                        for p in result))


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
            "counter_predicate_unconfirmed", "counter_actor_unconfirmed",
            "explicit_counter_relation_missing", "counter_event_unconfirmed",
        }:
            return gap
        witness, category = positive_witness(claim)
        if not witness or scores is None or event_periods(claim) != event_periods(quote):
            return gap
        if UNCERTAIN.search(quote) or re.search(r"만약|가정|오해|부인|사실무근|인용|제외|[“\"‘]|(?:라면|다면|더라도)", quote):
            return gap
        if not all(v["contradiction"] >= .95 for v in scores.values()):
            return gap
        if category:
            # A class mentioned as customer or object cannot witness existence.
            if not re.search(r"(?:^|\s)(?:일부\s+|대|중소|중견)?"+category+r"(?:들)?(?:은|는|이|가)\s", quote):
                return gap
        elif not event_actors(claim) or event_actors(claim) != event_actors(quote):
            return gap
        if support_gaps(witness, quote):
            return gap
        evidence = checked_scores(score, quote, witness)
        return None if all(v["entailment"] >= .95 for v in evidence.values()) else gap

    return check
