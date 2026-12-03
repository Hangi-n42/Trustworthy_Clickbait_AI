"""Find finite past proposal verbs in previously used, non-sealed source articles."""

import argparse
from unittest.mock import patch
from collections import Counter
from contextlib import ExitStack
from functools import partial
import json
import os
from pathlib import Path
import re
from statistics import fmean, median
from zipfile import ZipFile

from clue.citation import (
    STANCE,
    V7_1_R9,
    V7_1_R10,
    checked_scores,
    has_proposal,
    model_claim,
    support_gaps,
    supported,
)
from clue.citation_roles import checked_role, event_periods
from clue.core import canonical, digest, sentences, text_hash
from clue.models import hash_file
from tools.article_study.paired_claim_trial import classify_r10 as classify


def finite_verbs(text, kiwi):
    if not any(word in text for word in ("건의", "제안")):
        return set()
    tokens = kiwi.tokenize(text)
    return {
        a.form
        for a, b, c, d in zip(tokens, tokens[1:], tokens[2:], tokens[3:])
        if a.form in ("건의", "제안")
        and a.tag == "NNG"
        and (b.form, b.tag) == ("하", "XSV")
        and (c.form, c.tag) == ("었", "EP")
        and (d.form, d.tag) == ("다", "EF")
    }


def prepare(split_root, source_dir, *, alternatives=False):
    from kiwipiepy import Kiwi

    kiwi = Kiwi(num_workers=1)
    manifest = json.loads((split_root / "public_manifest.json").read_bytes())
    ledger = json.loads((split_root / "group_hash_ledger.json").read_bytes())
    sealed = {
        r[field]
        for r in ledger["sealed_isolated"]
        for field in ("original_group", "effective_hash")
    }
    seen = set()
    totals = Counter()
    rows = []
    archives = {}
    with ExitStack() as stack:
        for split, n in (("calibration", 300), ("selection", 300), ("p2_check", 120)):
            stem = f"{split}_{n}"
            directory = split_root / "handoff_for_inference_NO_LABELS"
            articles = [
                json.loads(line)
                for line in (directory / (stem + ".articles.jsonl"))
                .read_bytes()
                .splitlines()
            ]
            if (
                len(articles) != n
                or digest(articles) != manifest["splits"][split]["articles_digest"]
            ):
                raise ValueError("unexpected_nonsealed_split")
            refs = (
                split_root / "private_source_references" / (stem + ".source_ref.jsonl")
            )
            groups = {r["case_id"]: r for r in ledger[split]}
            for article, line in zip(
                articles, refs.read_bytes().splitlines(), strict=True
            ):
                ref = json.loads(line)
                group = groups[article["case_id"]]
                if (
                    not article["local_inference"]
                    or article["case_id"] != ref["case_id"]
                    or ref["group"] != group["original_group"]
                    or group["version"] != article["version"]
                    or group["effective_hash"] != text_hash(article["body"])
                    or {ref["group"], group["effective_hash"]} & sealed
                    or ref["group"] in seen
                ):
                    raise ValueError("source_not_in_distinct_permitted_groups")
                seen.add(ref["group"])
                label_archive = ref["source"].partition("/")[0]
                if not re.fullmatch(
                    r"VL_Part[12]_(?:NonClickbait_Auto|Clickbait_(?:Auto|Direct))_(EC|IS|GB)\.zip",
                    label_archive,
                ):
                    raise ValueError("unexpected_archive")
                name = "VS" + label_archive[2:]
                if name not in archives:
                    archive = stack.enter_context(ZipFile(source_dir / name))
                    members = {
                        Path(m).stem: m
                        for m in archive.namelist()
                        if m.endswith(".json")
                    }
                    if len(members) != sum(
                        m.endswith(".json") for m in archive.namelist()
                    ):
                        raise ValueError("ambiguous_source_members")
                    archives[name] = archive, members
                archive, members = archives[name]
                raw = json.loads(archive.read(members[ref["news_id"]]))
                if set(raw) != {"sourceDataInfo"}:
                    raise ValueError("expected_source_only")
                src = raw["sourceDataInfo"]
                if (
                    src["newsID"] != ref["news_id"]
                    or text_hash(src["newsContent"]) != ref["group"]
                ):
                    raise ValueError("source_mismatch")
                totals["source_articles"] += 1
                article_terms = set()
                pool = sentences(src["newsContent"])
                for q in pool:
                    totals["source_sentences"] += 1
                    terms = finite_verbs(q["text"], kiwi)
                    if terms:
                        rows.append(
                            dict(
                                claim=src["newsTitle"],
                                quote=q["text"],
                                terms=sorted(terms),
                            )
                        )
                        if alternatives:
                            rows[-1]["alternatives"] = [
                                x["text"] for x in pool if x["id"] != q["id"]
                            ]
                        article_terms.update(terms)
                totals["matched_articles"] += int(bool(article_terms))
                for term in article_terms:
                    totals[term + "_articles"] += 1
    return dict(totals=totals, rows=rows)


def evaluate(data, score):
    checks = {
        "r9": partial(support_gaps, version=V7_1_R9),
        "r10": partial(support_gaps, version=V7_1_R10),
    }
    outcomes = {}
    decision_changes = 0
    for item in data["rows"]:
        claim, quote = item["claim"], item["quote"]
        decisions = []
        for name, check in checks.items():
            decision = classify(claim, [quote], score, checked_role, gap_check=check)
            decisions.append(decision)
            gap = "proposal" in check(claim, quote)
            for term in item["terms"]:
                # Keep the counter/particle context intact and prevent another
                # marker elsewhere in the sentence from satisfying this check.
                isolated = re.sub(
                    STANCE["proposal"], lambda m: m[0] if m[0] == term else " ", quote
                )
                recognized = (
                    bool(re.search(STANCE["proposal"], isolated))
                    if name == "r9"
                    else has_proposal(isolated)
                )
                stats = outcomes.setdefault(term, {}).setdefault(name, Counter())
                stats["examined"] += 1
                stats["marker_detected"] += int(recognized)
                # Component control only. This fixed headline activates the
                # certainty check and carries no article-level truth label.
                stats["proposal_gap_with_control_headline"] += int(
                    "proposal" in check("위원회가 사업을 승인했다.", quote)
                )
                stats["target_alone_triggers_control"] += int(
                    "proposal" in check("위원회가 사업을 승인했다.", isolated)
                )
                stats["proposal_gap_with_published_title"] += int(gap)
                stats["stopped_at_conditions_including_proposal"] += int(
                    gap
                    and decision.get("reasons", {}).get("support")
                    == "claim_conditions_unconfirmed"
                )
                stats["prediction_" + decision["prediction"]] += 1
                stats[
                    "first_support_"
                    + str(
                        decision.get("reasons", {}).get("support")
                        or decision.get("reason")
                        or "pass"
                    )
                ] += 1
        decision_changes += decisions[0] != decisions[1]
    return dict(
        **data["totals"],
        matched_sentences=len(data["rows"]),
        changed_verdict_or_reason=decision_changes,
        outcomes=outcomes,
    )


def allow_one_sided_period(claim, quote, kind, scores):
    reason = checked_role(claim, quote, kind, scores)
    if reason == "counter_period_unconfirmed" and (
        bool(event_periods(claim)) != bool(event_periods(quote))
    ):
        # Scope this counterfactual to one serial replay call. The shipped rule
        # file is part of the Phase 1 fingerprint.
        with patch("clue.citation_roles.event_periods", return_value=set()):
            return checked_role(claim, quote, kind, scores)
    return reason


def score_details(rows, score):
    from tools.article_study.rtx_score_probe import (
        MODELS,
        LABELS,
        failure_pattern,
        rank_label,
    )

    patterns = Counter()
    counter_stops = Counter()
    period_mismatches = Counter()
    period_control = Counter()
    verdict_changes = Counter()
    votes = []
    for row in rows:
        claim, quote = row["claim"], row["quote"]
        result = classify(claim, [quote], score, checked_role)
        distribution = checked_scores(score, quote, model_claim(claim))
        if (
            result["prediction"] != "insufficient"
            or result["reasons"]["support"] != "meaning_unconfirmed"
            or supported(distribution, "entailment")
        ):
            raise ValueError("original_support_stop_not_reproduced")
        votes.append(distribution)

        # Reuse the exact forward scores for both directions in the intervention.
        def frozen_score(premise, hypothesis):
            if (premise, hypothesis) != (quote, model_claim(claim)):
                raise ValueError("different_control_input")
            return distribution

        control = classify(claim, [quote], frozen_score, allow_one_sided_period)
        verdict_changes[result["prediction"] + "->" + control["prediction"]] += 1
        if result["reasons"]["counter"] == "counter_period_unconfirmed":
            period_control[control["reasons"]["counter"] or "pass"] += 1
        elif control != result:
            raise ValueError("unrelated_control_change")
        patterns[failure_pattern(distribution, "support")] += 1
        if supported(distribution, "contradiction"):
            reason = result["reasons"]["counter"]
            if not reason or reason == "meaning_unconfirmed":
                raise ValueError("expected_counter_role_stop")
            counter_stops[reason] += 1
            if reason == "counter_period_unconfirmed":
                title_periods, quote_periods = (
                    event_periods(claim),
                    event_periods(quote),
                )
                if title_periods == quote_periods:
                    raise ValueError("period_stop_not_reproduced")
                if not title_periods:
                    period_mismatches["quote_only"] += 1
                elif not quote_periods:
                    period_mismatches["title_only"] += 1
                elif title_periods.isdisjoint(quote_periods):
                    period_mismatches["no_common_marker"] += 1
                else:
                    period_mismatches["partial_overlap"] += 1
    if len(votes) != 7 or sum(counter_stops.values()) != 4:
        raise ValueError("unexpected_matched_cohort")
    models = {}
    for model in MODELS:
        values = [v[model] for v in votes]
        models[model] = {
            "mean": {k: round(fmean(v[k] for v in values), 5) for k in LABELS},
            "median_support": round(median(v["entailment"] for v in values), 5),
            "highest": Counter(rank_label(v) for v in values),
            "support_at_least_090": sum(v["entailment"] >= 0.90 for v in values),
        }
    return dict(
        models=models,
        support_failure_patterns=patterns,
        both_korean_support_at_least_090=sum(
            min(v["ko"]["entailment"], v["cross"]["entailment"]) >= 0.90 for v in votes
        ),
        unanimous_neutral=sum(
            all(rank_label(d) == "neutral" for d in v.values()) for v in votes
        ),
        counter_score_pass=sum(supported(v, "contradiction") for v in votes),
        counter_first_role_stop=counter_stops,
        period_marker_mismatch=period_mismatches,
        period_control_next_counter_stop=period_control,
        period_control_verdict_transitions=verdict_changes,
    )


def alternative_sentence_check(data, score):
    if (
        len(data["rows"]) != data["totals"]["matched_articles"]
        or len(data["rows"]) != 7
    ):
        raise ValueError("expected_one_fixed_quote_per_article")
    outcomes, article_counts, after_score_stops = Counter(), Counter(), Counter()
    for row in data["rows"]:
        initial = classify(row["claim"], [row["quote"]], score, checked_role)
        if initial["prediction"] != "insufficient":
            raise ValueError("different_original_prediction")
        seen = set()
        for sentence in row["alternatives"]:
            result = classify(row["claim"], [sentence], score, checked_role)
            prediction = result["prediction"]
            if (
                prediction == "not_run"
                and result.get("reason") != "citation_pair_too_long"
                and result.get("reason") != "nli_full_pair_exceeds_budget"
            ):
                raise ValueError("incomplete_alternative_inference")
            outcomes[prediction] += 1
            seen.add(prediction)
            if prediction == "not_run":
                continue
            reason = result["reasons"]["counter"]
            if reason != "meaning_unconfirmed":
                after_score_stops[reason or "pass"] += 1
                seen.add("counter_score_pass")
        article_counts.update(seen)
    return dict(
        articles=len(data["rows"]),
        alternate_sentences=sum(outcomes.values()),
        predictions=outcomes,
        articles_with_any=article_counts,
        counter_score_pass_first_role=after_score_stops,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare")
    for arg in ("split-root", "source-dir", "private-out"):
        prep.add_argument("--" + arg, type=Path, required=True)
    run = sub.add_parser("run")
    for arg in ("input", "nli", "citation", "out"):
        run.add_argument("--" + arg, type=Path, required=True)
    run.add_argument("--input-sha256", required=True)
    run.add_argument("--score-details", action="store_true")
    prep.add_argument("--alternatives", action="store_true")
    run.add_argument("--alternatives", action="store_true")
    args = p.parse_args()
    if args.command == "prepare":
        data = prepare(args.split_root, args.source_dir, alternatives=args.alternatives)
        with open(
            args.private_out,
            "x",
            encoding="utf-8",
            opener=lambda path, flags: os.open(path, flags, 0o600),
        ) as f:
            f.write(canonical(data))
        print(canonical(data["totals"]))
    else:
        import torch
        from tools.article_study.claim_ablation import load_score

        gpu = torch.cuda.get_device_name(0)
        if "RTX 4070" not in gpu or hash_file(args.input) != args.input_sha256:
            raise ValueError("unexpected_input_or_device")
        data = json.loads(args.input.read_bytes())
        score = load_score(args.nli, args.citation)
        result = evaluate(data, score)
        if args.score_details:
            result["score_details"] = score_details(data["rows"], score)
        if args.alternatives:
            result["alternative_sentences"] = alternative_sentence_check(data, score)
        result["gpu"] = gpu
        with args.out.open("x", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
