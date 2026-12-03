"""Source-bound claim nominations for reviewer experiments. No reader approval is issued."""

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
