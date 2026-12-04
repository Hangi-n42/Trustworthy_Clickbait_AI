"""Verify verbatim title parts against the selected sentences only.

The stored score matrix is input to the same deterministic check at delivery.
Extra article text may identify a missing issuer only in the audited earnings grammar.
"""

import math
import re
from pathlib import Path

from .core import (
    NOTICE,
    REASONS,
    digest,
    material_terms,
    read_json,
    sentences,
    title_parts,
    validate_candidate,
)
from .citation_witness import (
    area_comparison,
    area_model_text,
    mixed_round_gaps,
    joint_witnesses,
    coordinated_spans,
    measure_gaps,
    measures,
    model_claim,
    meaning_gaps,
    rate_witness,
)
from .citation_composition import composition
from .citation_agreement import corroborated_amount, counter_gap, direct_counter
from .metric_answer import FACT, QUESTION, issuer_text, mentions_metric_amount, reported_answer
from .financial_citation import HEAD, check_financial_citation

PREVIOUS_VERSION = "citation-alignment-v5.2"
V6 = "citation-alignment-v6"
V7 = "citation-alignment-v7-r3"
V7_1_R9 = "citation-alignment-v7.1-r9"
V7_1_R10 = "citation-alignment-v7.1-r10"
V7_1_R11 = "citation-alignment-v7.1-r11"
V7_1_R12 = "citation-alignment-v7.1-r12"
V7_1_R13 = "citation-alignment-v7.1-r13"
AGREEMENT_VERSIONS = (V7_1_R12, V7_1_R13)
METRIC_VERSIONS = (V7_1_R11, *AGREEMENT_VERSIONS)
CLAIM_VERSIONS = (V7_1_R9, V7_1_R10, *METRIC_VERSIONS)
VERSION = V7_1_R13
VERSIONS = {PREVIOUS_VERSION, V6, V7, *CLAIM_VERSIONS}
REV = "3778d23ecb30a63babb17f5efb37b1493b08d975"
ROLES = {"support": "entailment", "counter": "contradiction"}
LABELS = {"entailment", "contradiction", "neutral"}
CROSS_REV = "7ca6c75b25311a95a7aee8458b63fba7c2762cec"
SNAPSHOTS = {
    "ko": ("Huffon/klue-roberta-base-nli", REV, "citation_weights.json"),
    "cross": (
        "ehdwns1516/klue-roberta-base-kornli",
        CROSS_REV,
        "citation_cross_weights.json",
    ),
}
# These additions change the strength or scope of a claim even without digits.
QUALIFIERS = re.compile(
    r"최초|유일|최대|최소|전면|전국|전원|전부|모든|반드시|무조건|단독|(?:첫|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*번째"
)


class KoreanCitationNLI:
    def __init__(self, directory, device, inventory):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        from .models import hash_file

        expected = read_json(Path(__file__).with_name(inventory))
        root = Path(directory)
        # Do not allow Transformers to prefer an unverified local weight or tokenizer.
        extras = (
            {p.name for p in root.iterdir() if p.is_file()}
            - set(expected)
            - {"README.md", ".gitattributes", "LICENSE"}
        )
        if extras or any(hash_file(root / name) != h for name, h in expected.items()):
            raise ValueError("citation_snapshot_mismatch")
        self.tokenizer = AutoTokenizer.from_pretrained(root, local_files_only=True)
        self.model = (
            AutoModelForSequenceClassification.from_pretrained(
                root, local_files_only=True, use_safetensors=False, weights_only=True
            )
            .to(device)
            .eval()
        )
        self.labels = [self.model.config.id2label[i].lower() for i in range(3)]
        if set(self.labels) != LABELS:
            raise ValueError("citation_model_labels")
        self.device, self.torch = device, torch

    def __call__(self, premise, claim):
        # This checkpoint uses a BERT tokenizer with a RoBERTa encoder whose
        # segment embedding table has one row. The [SEP] still separates each pair.
        tokens = self.tokenizer(
            premise,
            claim,
            return_tensors="pt",
            truncation=False,
            return_token_type_ids=False,
        )
        if tokens.input_ids.shape[1] > self.model.config.max_position_embeddings - 2:
            raise ValueError("citation_pair_too_long")
        with self.torch.inference_mode():
            probs = self.model(**tokens.to(self.device)).logits[0].softmax(0).tolist()
        return dict(zip(self.labels, probs))


def parts_of(title):
    parts = []
    # Split coordinated events only when the next clause explicitly names its subject.
    # A company followed by a comma and its predicate remains one proposition.
    boundary = re.compile(
        r"(?<=다),\s+(?=[가-힣A-Za-z]{2,}(?:은|는|이|가)\s)"
        r"|(?<=했고)\s+(?=[가-힣A-Za-z]{2,}(?:은|는|이|가)\s)"
    )
    for source in title_parts(title):
        start = source["start"]
        for cut in boundary.finditer(source["claim"]):
            end = source["start"] + cut.start()
            parts.append(dict(start=start, end=end, claim=title[start:end]))
            start = source["start"] + cut.end()
        parts.append(
            dict(start=start, end=source["end"], claim=title[start : source["end"]])
        )
    if len(parts) > 8:
        raise ValueError("citation_part_budget")
    if not parts:
        raise ValueError("title_parts_empty")
    return parts


def fixed_record(article, candidate, score, *, recovery=False, version=VERSION):
    if version not in CLAIM_VERSIONS:
        raise ValueError("unsupported_citation_version")
    quotes = validate_candidate(article, candidate)
    if not article["local_inference"]:
        raise ValueError("local_rights_missing")
    parts = parts_of(article["title"])
    record = {
        "version": version,
        "recovery": recovery,
        "binding": digest([version, article, candidate, recovery]),
        "matrix": [],
        "joint": None,
    }
    if HEAD.fullmatch(article["title"].strip()):
        return record
    if area_model_text(article["title"]) != article["title"]:
        raw_score = score

        def area_score(premise, claim):
            return raw_score(area_model_text(premise), area_model_text(claim))

        score = area_score
    record["matrix"] = [
        [checked_scores(score, q["text"], model_claim(part["claim"])) for q in quotes]
        for part in parts
    ]
    if (
        len(quotes) > 1
        and not candidate["counter"]
        and (len(parts) > 1 or joint_witnesses(article["title"], quotes))
    ):
        premise = " ".join(q["text"] for q in sorted(quotes, key=lambda q: q["id"]))
        record["joint"] = checked_scores(score, premise, model_claim(article["title"]))
    return record


def valid_distribution(v):
    return (
        isinstance(v, dict)
        and set(v) == LABELS
        and all(
            type(x) in (float, int) and math.isfinite(x) and 0 <= x <= 1
            for x in v.values()
        )
        and math.isclose(sum(v.values()), 1, abs_tol=1e-4)
    )


def paired(primary, secondary, baseline):
    def evaluate(premise, claim):
        return {
            "ko": primary(premise, claim),
            "cross": secondary(premise, claim),
            "baseline": baseline(premise, claim),
        }

    return evaluate


def load_citation_models(directory, device, baseline):
    scorers = [
        KoreanCitationNLI(Path(directory) / name, device, inventory)
        for name, (_, _, inventory) in SNAPSHOTS.items()
    ]
    return paired(*scorers, baseline)


def valid_scores(scores):
    return (
        isinstance(scores, dict)
        and set(scores) == {"ko", "cross", "baseline"}
        and all(valid_distribution(v) for v in scores.values())
    )


def checked_scores(score, premise, claim):
    scores = score(premise, claim)
    if not valid_scores(scores):
        raise ValueError("invalid_citation_scores")
    return scores


def supported(scores, label, recovery=False):
    primary, cross = scores["ko"], scores["cross"]
    base = scores["baseline"]
    prior_agrees = base[label] > max(v for k, v in base.items() if k != label)
    both_strong = min(primary[label], cross[label]) >= 0.90
    if recovery:
        return both_strong and prior_agrees
    opposite = "contradiction" if label == "entailment" else "entailment"
    rejected = (
        max(primary[opposite], cross[opposite]) >= 0.90
        and max(primary[label], cross[label]) <= 0.12
    )
    insufficient = min(primary["neutral"], cross["neutral"]) >= 0.90
    return both_strong or (prior_agrees and not rejected and not insufficient)


def missing_anchors(claim, quote):
    def anchors(text):
        text = re.sub(r"(?<=\d),(?=\d)", "", text)
        nums, names = material_terms(text)
        return nums | names | {s.replace(" ", "") for s in QUALIFIERS.findall(text)}

    return sorted(anchors(claim) - anchors(quote))


# Veto unqualified support when the selected sentence explicitly limits the claim.
# Different wording of the same stance is allowed; a missed alias conservatively holds.
STANCE = {
    "denial": r"사실무근|사실이\s*아니|사실이\s*아닌|허위|오보|부인(?:했|하|한|한다)|근거가\s*없",
    "proposal": r"검토|논의|제안|건의|고려",
    "uncertainty": r"미확정|미정|불확실|확정되지|결정되지",
}
# In a counted noun phrase, 건 is a classifier and 의 is a particle.
# Require the end of the token so verb/noun forms like 건의했다 survive.
COUNT_GENITIVE = re.compile(
    r"(?:(?<!\d)\d+(?:[,.]\d+)*(?:[만억천백])?여?|(?<!\w)(?:몇|여러|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|수십|수백|수천|수만))"
    r"\s*건의(?!\w)"
)


def has_proposal(text):
    return bool(re.search(STANCE["proposal"], COUNT_GENITIVE.sub(" ", text)))


APPROX = re.compile(
    r"(?:(?<![가-힣])약\s*(?P<pre>\d+(?:[.,]\d+)*%?)|(?P<post>\d+(?:[.,]\d+)*%?)\s*(?:가까이|가량|정도|안팎|내외))"
)


# A temporal sequence alone cannot identify the actor who caused an event.
CAUSATIVE = re.compile(r"유발|초래|야기|일으(?:켰|킨|키)|발생시(?:켰|킨|키)|촉발")
CAUSE_SOURCE = re.compile(CAUSATIVE.pattern + r"|때문|탓으로|원인|영향으로|결과로")
DURATION = re.compile(
    r"(?:몇|여러|[한두세네]|(?:수십|수백|여덟|다섯|여섯|일곱)|[0-9]+(?:\.[0-9]+)?)"
    r"\s*(시간|개월|달|주일|주간|분간|일간|년간)(?=\s|$|[.,!?]|[이가을를에으로은는간째입만도가])"
)
DURATION_UNITS = {
    "개월": "month",
    "달": "month",
    "주일": "week",
    "주간": "week",
    "분간": "minute",
    "일간": "day",
    "년간": "year",
    "시간": "hour",
}


# Preserve the owner of each quantity when a sentence lists parallel observations.
QUANTITY = re.compile(
    r"(?P<label>[가-힣]{2,20})\s+(?P<value>[0-9]+(?:[,.][0-9]+)*)\s*"
    r"(?P<unit>가구|억원|만원|조원|명|건|곳|대|원|%)"
)
QUANTIFIED_GROUP = re.compile(r"(?:모든|전체)\s+([가-힣]+)")
AGE_AT_EVENT = re.compile(r"\d+\s*(?:대|세|살)(?:\s*(?:초반|중반|후반))?")
BECAME = re.compile(r"(?:이|가|로)\s*(?:되었|됐|되기|되면서|된다)")


def nominal(text):
    return re.sub(
        r"(?:들)?(?:에서는|에는|에서|에게|으로|은|는|이|가|을|를|의|들)$", "", text
    )


def binding_gaps(claim, quote):
    def pairs(text):
        return {
            (nominal(m["label"]), m["unit"], m["value"].replace(",", ""))
            for m in QUANTITY.finditer(text)
        }

    required = pairs(claim)
    source = pairs(quote)
    gaps = []
    for label, unit, value in sorted(required):
        # Only police an explicit parallel series in this grammar.
        if (
            sum(u == unit for _, u, _ in required) >= 2
            and (label, unit, value) not in source
        ):
            gaps.append("quantity_binding:" + label)
    groups = {nominal(m) for m in QUANTIFIED_GROUP.findall(claim)}
    quoted_groups = {nominal(m) for m in QUANTIFIED_GROUP.findall(quote)}
    if groups and quoted_groups and groups.isdisjoint(quoted_groups):
        gaps.append("quantified_group_unconfirmed")
    if AGE_AT_EVENT.search(claim) and BECAME.search(claim) and not BECAME.search(quote):
        gaps.append("transition_at_age_unconfirmed")
    return gaps


def support_gaps(claim, quote, version=VERSION):
    if version == PREVIOUS_VERSION:
        gaps = missing_anchors(claim, quote)
    else:
        quantity_claim, quantity_quote, area_gaps = (
            area_comparison(claim, quote)
            if version in CLAIM_VERSIONS
            else (claim, quote, [])
        )
        claim_text, required, owners = measures(quantity_claim)
        quote_text, evidence, source_owners = measures(quantity_quote)
        gaps = (
            area_gaps
            + missing_anchors(claim_text, quote_text)
            + measure_gaps(required, owners, evidence, source_owners)
            + meaning_gaps(claim, quote)
        )
    gaps += binding_gaps(claim, quote)
    if CAUSATIVE.search(claim) and not CAUSE_SOURCE.search(quote):
        gaps.append("causal_attribution_unconfirmed")
    claimed_units = {DURATION_UNITS[m] for m in DURATION.findall(claim)}
    source_units = {DURATION_UNITS[m] for m in DURATION.findall(quote)}
    if claimed_units and source_units and claimed_units.isdisjoint(source_units):
        gaps.append("duration_unit_unconfirmed")
    for name, pattern in STANCE.items():
        if name == "proposal" and not re.search(
            r"확정|완료|체결|승인|허가|도입|시행|지급|발표|매각|공개|시작|재개|중단",
            claim,
        ):
            continue
        if name == "proposal" and version in (V7_1_R10, V7_1_R13):
            if has_proposal(quote) and not has_proposal(claim):
                gaps.append(name)
        elif re.search(pattern, quote) and not re.search(pattern, claim):
            gaps.append(name)

    def approximations(text):
        return {m["pre"] or m["post"] for m in APPROX.finditer(text)}

    for value in approximations(quote) - approximations(claim):
        if re.search(r"(?<![.,0-9])" + re.escape(value) + r"(?![.,0-9])", claim):
            gaps.append("approximate:" + value)
    if "마감" in claim and not re.search(
        r"마감|장[을이]\s*(?:마쳤|끝|마감)|종가", quote
    ):
        gaps.append("market_close")
    return gaps


def complementary_hints(part, quotes, row, recovery, version):
    """Record literal witnesses for reviewer follow-up, without granting coverage."""
    hints = []
    for primary, scores in zip(quotes, row):
        if primary["kind"] != "support" or not supported(
            scores, "entailment", recovery
        ):
            continue
        gaps = support_gaps(part["claim"], primary["text"], version)
        for other in quotes:
            if other["kind"] != "support" or other["id"] == primary["id"]:
                continue
            other_gaps = set(support_gaps(part["claim"], other["text"], version))
            literal = [
                g
                for g in gaps
                if g not in other_gaps
                and (
                    g == "market_close"
                    or g.startswith(("measure:", "metric:"))
                    or g in missing_anchors(part["claim"], "")
                )
            ]
            if literal:
                hints.append(
                    dict(
                        part_start=part["start"],
                        primary=primary["id"],
                        possible_witness=other["id"],
                        details=literal,
                    )
                )
    return hints


def inspect_record(article, candidate, record):
    quotes = validate_candidate(article, candidate)
    if not article["local_inference"]:
        raise ValueError("local_rights_missing")
    if (
        not isinstance(record, dict)
        or set(record) != {"version", "binding", "matrix", "joint", "recovery"}
        or record["version"] not in VERSIONS
        or type(record["recovery"]) is not bool
        or record["binding"]
        != digest(
            ([record["version"]] if record["version"] != PREVIOUS_VERSION else [])
            + [article, candidate, record["recovery"]]
        )
    ):
        raise ValueError("citation_record_mismatch")
    parts = parts_of(article["title"])
    result = {
        "rejected": [],
        "coverage": [],
        "uncovered": [],
        "context_ids": [],
        "reason": None,
    }
    if HEAD.fullmatch(article["title"].strip()):
        if record["matrix"] != [] or record["joint"] is not None:
            raise ValueError("unexpected_financial_matrix")
        fields = check_financial_citation(article, candidate)
        result["financial"] = fields
        # Publish only verified source positions. The issuer context is visible as context.
        if fields["decision"] != "pass":
            return dict(
                result, reason=fields["reason"], uncovered=[p["claim"] for p in parts]
            )
        for i, part in enumerate(parts):
            keys = (
                tuple(fields["fields"])
                if len(parts) == 1
                else (
                    ("company", "period", "amount_won")
                    if i == 0
                    else ("yoy_rate_pct", "direction")
                )
            )
            evidence = sorted(
                {n for k in keys for n in fields["fields"][k]["sentence_ids"]}
            )
            result["coverage"].append(dict(part, support=evidence, counter=[]))
        result["context_ids"] = sorted(
            {i for p in result["coverage"] for i in p["support"]}
            - set(candidate["support"])
        )
        return result
    matrix = record["matrix"]
    if not isinstance(matrix, list) or len(matrix) != len(parts):
        raise ValueError("citation_matrix_shape")
    used = set()
    for index, (part, row) in enumerate(zip(parts, matrix)):
        if (
            not isinstance(row, list)
            or len(row) != len(quotes)
            or not all(valid_scores(v) for v in row)
        ):
            raise ValueError("citation_matrix_shape")
        linked = dict(part, support=[], counter=[])
        for q, v in zip(quotes, row):
            kind = q["kind"]
            gaps = (
                support_gaps(part["claim"], q["text"], record["version"])
                if kind == "support"
                else []
            )
            if record["version"] in METRIC_VERSIONS and QUESTION.fullmatch(part["claim"]):
                # Interrogatives request a value. They cannot corroborate or contradict a fact.
                previous = result["coverage"][-1] if index else None
                if kind == "support" and previous and q["id"] in previous["support"]:
                    answer = reported_answer(previous["claim"], q["text"])
                    if previous["counter"] or (
                        answer is None and mentions_metric_amount(previous["claim"], q["text"])
                    ):
                        result["amount_conflict"] = True
                    elif answer:
                        linked.setdefault("answers", []).append(dict(answer, sentence=q["id"]))
                        linked["support"].append(q["id"])
                        used.add(q["id"])
                continue
            if kind == "support" and record["version"] in METRIC_VERSIONS:
                fact = FACT.fullmatch(part["claim"])
                if fact and fact["value"] and not reported_answer(part["claim"], q["text"]):
                    gaps.append("reported_metric_value_unconfirmed")
            linked_rate = (
                record["version"] != PREVIOUS_VERSION
                and not record["recovery"]
                and kind == "support"
                and any(
                    p["entailment"] > max(p["neutral"], p["contradiction"])
                    for p in v.values()
                )
                and all(p["contradiction"] < 0.95 for p in v.values())
                and rate_witness(part["claim"], q["text"])
            )
            if record["version"] in AGREEMENT_VERSIONS and kind == "counter":
                gap = counter_gap(part["claim"], q["text"])
                if gap:
                    gaps.append(gap)
            linked_counter = (record["version"] in AGREEMENT_VERSIONS and kind == "counter"
                              and not record["recovery"] and direct_counter(part["claim"], q["text"], v))
            if (not (linked_rate or linked_counter or supported(v, ROLES[kind], record["recovery"]))) or gaps:
                result["rejected"].append(
                    {
                        "part_start": part["start"],
                        "sentence": q["id"],
                        "scores": v,
                        "gaps": gaps,
                    }
                )
                continue
            linked[kind].append(q["id"])
            used.add(q["id"])
        answers = linked.get("answers", [])
        if len(answers) > 1:
            if record["version"] in AGREEMENT_VERSIONS and corroborated_amount(answers, quotes):
                first, *others = answers
                linked["answers"] = [dict(first, corroboration=others)]
            else:
                result["amount_conflict"] = True
        if result.get("amount_conflict") and QUESTION.fullmatch(part["claim"]):
            # Multiple possible answers require disambiguation before displaying any of them.
            linked.pop("answers", None)
            linked["support"].clear()
        result["coverage"].append(linked)
        if not linked["support"] and not linked["counter"]:
            result["uncovered"].append(part["claim"])
            if record["version"] != PREVIOUS_VERSION and len(quotes) > 1:
                hints = complementary_hints(
                    part, quotes, row, record["recovery"], record["version"]
                )
                if hints:
                    result.setdefault("review_hints", []).extend(hints)
    complementary = (
        record["version"] != PREVIOUS_VERSION
        and len(parts) == 1
        and joint_witnesses(article["title"], quotes)
    )
    need_joint = (
        len(quotes) > 1
        and not candidate["counter"]
        and (len(parts) > 1 or complementary)
    )
    if (need_joint and not valid_scores(record["joint"])) or (
        not need_joint and record["joint"] is not None
    ):
        raise ValueError("citation_joint_shape")
    bound_amount = FACT.fullmatch(article["title"]) if record["version"] in METRIC_VERSIONS else None
    if complementary and len(used) < len(quotes) and not (bound_amount and bound_amount["value"]):
        combined = " ".join(q["text"] for q in sorted(quotes, key=lambda q: q["id"]))
        if (
            supported(record["joint"], "entailment", recovery=True)
            and not support_gaps(article["title"], combined, record["version"])
            and not any(
                max(v["contradiction"] for v in edge.values()) >= 0.95
                for edge in matrix[0]
            )
        ):
            result["coverage"][0].update(
                support=sorted(q["id"] for q in quotes), jointly_required=True
            )
            result["uncovered"].clear()
            result.pop("review_hints", None)
            used.update(q["id"] for q in quotes)
    if result["uncovered"]:
        result["reason"] = "unsupported_title_part"
    elif len(used) != len(quotes):
        result["reason"] = "unjustified_quote"
    elif (
        record["version"] in CLAIM_VERSIONS
        and not candidate["counter"]
        and (round_gaps := mixed_round_gaps(article["title"], quotes))
    ):
        result.update(reason="joint_scope_unconfirmed", joint_gaps=round_gaps)
    elif need_joint:
        joint_pass = supported(record["joint"], "entailment", recovery=complementary)
        witness, gap = None, None
        if record["version"] in (V7, *CLAIM_VERSIONS) and len(parts) == 2:
            connector = article["title"][parts[0]["end"] : parts[1]["start"]].strip()
            if connector in ("…", "...", "그리고"):
                witness, gap = composition(
                    parts, quotes, result["coverage"], matrix, record["joint"]
                )
        # A recovered candidate must pass joint NLI as well; recovery never
        # bypasses a missing or conflicting relation.
        if record["recovery"]:
            witness = None
        if (record["version"] in AGREEMENT_VERSIONS and len(parts) == 2 and not record["recovery"]
                and any(a.get("corroboration") for a in result["coverage"][1].get("answers", []))
                and all(v["contradiction"] < 0.90 for v in record["joint"].values())):
            witness = {"basis": "same_reported_amount", "sentences": sorted(used)}
        if gap or not (joint_pass or witness):
            result["reason"] = "joint_scope_unconfirmed"
            if record["version"] in (V7, *CLAIM_VERSIONS):
                result["joint_gaps"] = [
                    gap or "relation_between_title_parts_unconfirmed"
                ]
        elif witness:
            result["joint_witness"] = witness
    return result


def preview(article, candidate, record):
    result = inspect_record(article, candidate, record)
    if result["reason"]:
        raise ValueError(result["reason"])
    quotes = validate_candidate(article, candidate)
    pool = sentences(article["body"])
    for n in result["context_ids"]:
        quotes.append(dict(pool[n - 1], kind="context"))
    return {
        "claim": article["title"],
        "reason": REASONS[candidate["reason"]],
        "quotes": quotes,
        "coverage": result["coverage"],
        "notice": NOTICE,
    }


def result_preview(article, result):
    from .citation_roles import checked_role

    return _preview_with_roles(article, result, checked_role)


def _preview_with_roles(article, result, role_check):
    from .core import checked_preview

    version, sep, _ = str(result.get("fingerprint", "")).partition(":")
    if version in AGREEMENT_VERSIONS and not str(result["fingerprint"]).startswith(version + ":docp1-v1:"):
        raise ValueError("citation_version_requires_article_profile")
    if sep and version in VERSIONS:
        record = result.get("citation_record")
        if not isinstance(record, dict) or record.get("version") != version:
            raise ValueError("citation_record_mismatch")
        checked = preview(article, result.get("candidate"), record)
        if str(result["fingerprint"]).partition(":")[2].startswith("docp1-v1:"):
            by_id = {q["id"]: q["text"] for q in checked["quotes"]}
            positions = {q["id"]: j for j, q in enumerate(checked["quotes"])}
            for i, part in enumerate(checked["coverage"]):
                for kind in ("support", "counter"):
                    for sentence_id in part[kind]:
                        scores = (
                            record["matrix"][i][positions[sentence_id]]
                            if record["matrix"]
                            else None
                        )
                        if version in METRIC_VERSIONS and part.get("answers"):
                            # The immediately preceding fact has passed this same final role check
                            # for this quote; inspect_record bound its exact metric and value.
                            continue
                        source = by_id[sentence_id]
                        if version in METRIC_VERSIONS and kind == "support" and reported_answer(part["claim"], source):
                            source = issuer_text(source)
                        gap = role_check(
                            part["claim"],
                            source,
                            kind,
                            scores,
                            combined=part.get("jointly_required", False),
                        )
                        if (version in METRIC_VERSIONS and kind == "support" and scores
                                and gap in {"support_clause_unconfirmed", "support_actor_unconfirmed"}
                                and reported_answer(part["claim"], by_id[sentence_id])
                                and any(scores[k]["entailment"] > max(scores[k]["neutral"], scores[k]["contradiction"])
                                        for k in ("ko", "cross"))):
                            gap = None
                        if (version in AGREEMENT_VERSIONS and kind == "counter" and scores and not record["recovery"]
                                and gap in {"counter_predicate_unconfirmed", "explicit_counter_relation_missing"}
                                and direct_counter(part["claim"], by_id[sentence_id], scores)):
                            gap = None
                        if gap:
                            raise ValueError(gap)
                if part.get("jointly_required") and joint_witnesses(
                    part["claim"], checked["quotes"]
                ):
                    cut = coordinated_spans(part["claim"])[0]
                    first, second = sorted(part["support"])
                    spans = (
                        (part["start"], part["start"] + cut.start(), first),
                        (part["start"] + cut.end(), part["end"], second),
                    )
                    part["witnesses"] = [
                        {
                            "start": lo,
                            "end": hi,
                            "text": article["title"][lo:hi],
                            "sentence": n,
                        }
                        for lo, hi, n in spans
                    ]
        return checked
    if "citation_record" in result or str(result.get("fingerprint", "")).startswith(
        "citation-alignment-"
    ):
        raise ValueError("unexpected_citation_version")
    return checked_preview(
        article,
        result.get("candidate"),
        result.get("relations") or [],
        result.get("part_relations"),
    )
