"""Source-bound claim nominations for reviewer experiments. No reader approval is issued."""

import re

from .citation import (
    VERSION,
    CLAIM_VERSIONS,
    V7_1_R9,
    checked_scores,
    model_claim,
    parts_of,
    support_gaps,
    supported,
)
from .citation_roles import (
    DENIAL,
    DIRECT_QUOTE,
    OBJECT,
    checked_role,
    event_actors,
    event_terms,
)
from .citation_scope import condition_review
from .core import digest, sentences, validate_article
from .models import linked_candidate, parse_model_json
from .selection import CAVEAT, MAX_NOMINATIONS, PARTICIPATION

# Only the reviewer audit uses this conservative coverage signal. A short
# article may legitimately need every sentence for one claim.
MIN_FULL_BODY_SENTENCES = 8
QUALIFIER_LEAD = re.compile(r"^(?:다만|단|이 중|그중)(?=[\s,])")


def claim_audit(article, nominations, score, *, role_check=checked_role, version=VERSION):
    validate_article(article)
    if not article["local_inference"]:
        raise ValueError("local_rights_missing")
    parts = parts_of(article["title"])
    linked_candidate(article, parts, nominations, nomination_limit=MAX_NOMINATIONS)
    return _audit_nominations(
        article,
        parts,
        nominations["links"],
        sentences(article["body"]),
        score,
        role_check,
        version=version,
    )


def _audit_nominations(
    article, parts, links, pool, score, role_check, *, full_body=None, version=VERSION
):
    result = []
    for part, row in zip(parts, links):
        claim = part["claim"]
        question = claim.endswith(("?", "？"))
        edges = []
        if full_body is not None and row["part"] in full_body:
            result.append(
                dict(
                    **part,
                    question=question,
                    edges=[],
                    nomination_issue="full_body_support",
                )
            )
            continue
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
                        elif role == "support" and support_gaps(
                            claim, quote["text"], version
                        ):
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
                if (
                    full_body is not None
                    and reason == "support_attribution_unconfirmed"
                ):
                    edge["attribution_detail"] = (
                        "quotation_or_speaker_unconfirmed"
                        if DIRECT_QUOTE.search(quote["text"])
                        else "direct_quote_not_detected"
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
        row_result = dict(**part, question=question, edges=edges)
        if full_body is not None and not edges:
            row_result["nomination_issue"] = "no_claim_nominations"
        result.append(row_result)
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


def _context_cues(body, pool, parts, links, full_body):
    # Keep cues out of the entailment premises. Their lexical signals are
    # useful for navigation but cannot establish the relation to the claim.
    selected = {
        row["part"]: set(row["support"] + row["counter"])
        for row in links
        if row["part"] not in full_body
    }
    context = {}
    for part, row in zip(parts, links):
        number = row["part"]
        if number in full_body:
            continue
        terms = event_terms(part["claim"])
        cues = []
        for sentence in pool:
            n, text = sentence["id"], sentence["text"]
            denial = DENIAL.search(text)
            if n in selected[number] or not (
                denial or CAVEAT.search(text) or PARTICIPATION.search(text)
            ):
                continue
            if terms & event_terms(text):
                basis = "claim_term_match"
            elif n - 1 in selected[number] and (lead := QUALIFIER_LEAD.match(text)):
                prior = pool[n - 2]
                actors = event_actors(prior["text"])
                next_actors = event_actors(text[lead.end() :].lstrip(", "))
                if (
                    not terms & event_terms(prior["text"])
                    or re.search(
                        r"\n[^\S\n]*\n", body[prior["end"] : sentence["start"]]
                    )
                    or (actors and next_actors and actors.isdisjoint(next_actors))
                ):
                    continue
                basis = "adjacent_qualifier"
            else:
                continue
            cues.append(dict(sentence=n, basis=basis, possible_denial=bool(denial)))
            context[n] = sentence
        part["context_cues"] = cues
    return [context[n] for n in sorted(context)]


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


def contrast_checker(score, *, version=VERSION):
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
        if support_gaps(witness, quote, version):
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
            or support_gaps(witness, tail, version)
            or re.search(
                r"듯|모른|가정|가령|가능|반문|주장|믿|생각|거짓|오류|착각|아니|생겼다면",
                tail,
            )
        ):
            return gap
        clause = checked_scores(score, tail, witness)
        return None if min(v["entailment"] for v in clause.values()) >= 0.90 else gap

    return check


def reviewer_row(article, result, score, *, propose_conditions=None):
    validate_article(article)
    identity = {
        "case_id": article["case_id"],
        "version": article["version"],
        "article_hash": digest(article),
    }
    if identity["article_hash"] != result.get("article_hash"):
        raise ValueError("article_version_mismatch")
    if not article["local_inference"]:
        return dict(**identity, held="local_rights_missing")

    generation = result.get("generation", {})
    source = generation.get("links")
    failure = result.get("errors", {}).get("generate")
    original = result.get("selection", {}).get("original") or result.get("candidate")
    if not original and failure != "claim_links_sentence_ids":
        if failure:
            held = (
                "nomination_not_run"
                if failure == "full_input_exceeds_budget"
                else "nomination_failed"
            )
            return dict(**identity, held=held, nomination_error=failure)
        held = "no_claim_nominations" if generation else "nomination_not_run"
        return dict(**identity, held=held)
    if source is None and not failure:
        return dict(**identity, held="no_claim_nominations")

    try:
        parts = parts_of(article["title"])
        pool = sentences(article["body"])
        count = len(pool)
        # The repair path logs its parsed links before checking the list limit.
        # Recover the original reason from its saved response for diagnosis only.
        reason = (
            original["reason"]
            if original
            else parse_model_json(generation.get("raw", ""))["reason"]
        )
        linked_candidate(
            article,
            parts,
            dict(reason=reason, links=source),
            nomination_limit=max(count, MAX_NOMINATIONS),
        )
        full_body = {
            row["part"]
            for row in source
            if count >= MIN_FULL_BODY_SENTENCES and len(row["support"]) == count
        }
        if any(
            len(row[role]) > MAX_NOMINATIONS and row["part"] not in full_body
            for row in source
            for role in ("support", "counter")
        ) or (failure and not (full_body and count > MAX_NOMINATIONS)):
            raise ValueError("claim_links_sentence_ids")
    except (KeyError, TypeError, ValueError) as exc:
        return dict(
            **identity, held="nomination_failed", nomination_error=failure or str(exc)
        )

    try:
        version = str(result.get("fingerprint", "")).partition(":")[0]
        if version not in CLAIM_VERSIONS:
            version = V7_1_R9
        audit = _audit_nominations(
            article,
            parts,
            source,
            pool,
            score,
            contrast_checker(score, version=version),
            full_body=full_body,
            version=version,
        )
    except RuntimeError as exc:
        return dict(**identity, held="verification_failed", verification_error=str(exc))
    audit["context_sentences"] = _context_cues(
        article["body"], pool, audit["parts"], source, full_body
    )
    if audit["complete"]:
        audit["review_status"] = "complete"
    elif any(
        edge["reason"] is None for part in audit["parts"] for edge in part["edges"]
    ):
        audit["review_status"] = "partial"
    else:
        audit["review_status"] = "held"
    if failure:
        audit["nomination_error"] = failure
    if propose_conditions is not None:
        audit["condition_review"] = condition_review(
            article["body"], pool, audit["parts"], source, full_body, propose_conditions
        )
    return {**identity, **audit}
