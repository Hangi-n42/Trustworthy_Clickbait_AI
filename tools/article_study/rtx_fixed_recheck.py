"""Re-run both frozen verifiers and the unresolved singleton directions on CUDA."""

import argparse
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from clue.citation import V7_1_R9, _preview_with_roles, fixed_record, support_gaps
from clue.citation_roles import checked_role
from clue.claim_audit import contrast_checker
from clue.core import canonical, digest, read_json, rows, sentences, strict_json
from clue.models import hash_file
from tools.article_study.claim_ablation import load_score
from tools.article_study.fixed_gate_probe import (
    KIND,
    TAGS,
    old_role_scenarios,
    recover_links,
)
from tools.article_study.replay_citation_stages import ARCHIVE


def reference_from_archive(path):
    if hash_file(path) != ARCHIVE:
        raise ValueError("wrong_a100_archive")
    with ZipFile(path) as z:
        input_hash = strict_json(z.read("versions.json"))["input_hashes"][
            "fixed-quotes.jsonl"
        ]
        result = {}
        for line in z.read("fixed-30.jsonl").splitlines():
            row = strict_json(line)
            result[row["input_hash"]] = {
                tag: {
                    v: h["outcomes"][v]["failure_reason"] or "pass"
                    for v in ("old", "new")
                }
                for tag, h in row["hypotheses"].items()
            }
    return dict(input_hash=input_hash, outcomes=result)


def decide(article, candidate, record, check):
    try:
        _preview_with_roles(
            article,
            dict(
                candidate=candidate,
                citation_record=record,
                fingerprint=V7_1_R9 + ":docp1-v1:comparison",
            ),
            check,
        )
    except ValueError as exc:
        reason = str(exc)
        # Only an observed verifier stop belongs in the aggregate. Configuration
        # failures must abort the experiment instead of counting as semantic holds.
        if reason in (
            "unsupported_title_part",
            "unjustified_quote",
            "joint_scope_unconfirmed",
            "explicit_counter_relation_missing",
            "same_assertion_not_counter",
            "independent_support_unconfirmed",
            "forecast_or_plan_used_as_fact",
        ) or (
            reason.startswith(("counter_", "support_"))
            and reason.endswith("_unconfirmed")
        ):
            return reason
        raise
    return "pass"


def collect_trials(inputs, reference):
    if hash_file(inputs) != reference["input_hash"]:
        raise ValueError("fixed_input_mismatch")
    paired, singletons = [], []
    seen = set()
    for item in rows(inputs):
        key = digest(item)
        if key in seen:
            raise ValueError("duplicate_input")
        seen.add(key)
        expected = reference["outcomes"][key]
        claim = item["claim"]["text"]
        article = dict(
            case_id=item["id"],
            version=item["article_version"],
            title=claim,
            body=item["body"],
            local_inference=True,
            quotation=False,
        )
        ids = [q["id"] for q in item["fixed_citations"]]
        pool = sentences(article["body"])
        quotes = [pool[n - 1] for n in ids]
        reasons = {t: expected[t]["old"] for t in TAGS}
        links = recover_links(reasons, [support_gaps(claim, q["text"], version=V7_1_R9) for q in quotes])
        scenarios = old_role_scenarios(claim, quotes, links, reasons)
        for tag in TAGS:
            candidate = dict(
                claim=claim,
                reason="context",
                **{
                    role: [n for n, r in zip(ids, tag, strict=True) if r == symbol]
                    for symbol, role in KIND.items()
                },
            )
            paired.append((article, candidate, expected[tag]))
            if reasons[tag] != "unjustified_quote":
                continue
            for pos, symbol in enumerate(tag):
                slot = pos, symbol
                if links[slot] and len({s[slot] for s in scenarios}) > 1:
                    single = dict(claim=claim, reason="context", support=[], counter=[])
                    single[KIND[symbol]] = [ids[pos]]
                    singletons.append((article, single, key))
    if seen != reference["outcomes"].keys() or (len(paired), len(singletons)) != (
        120,
        16,
    ):
        raise ValueError("regression_denominator_mismatch")
    return paired, singletons


def run(paired, singletons, score):
    checks = {"old": checked_role, "new": contrast_checker(score, version=V7_1_R9)}
    reproduction = {v: Counter() for v in checks}
    stopped = {v: Counter() for v in checks}
    for article, candidate, expected in paired:
        rec = fixed_record(article, candidate, score, version=V7_1_R9)
        for version, check in checks.items():
            actual = decide(article, candidate, rec, check)
            stopped[version][actual] += 1
            reproduction[version][
                "exact_first_stop"
                if actual == expected[version]
                else "different_first_stop"
            ] += 1
            reproduction[version]["same_decision"] += (actual == "pass") == (
                expected[version] == "pass"
            )

    outcomes = {v: Counter() for v in checks}
    unique = {v: Counter() for v in checks}
    seen = set()
    for article, candidate, input_key in singletons:
        rec = fixed_record(article, candidate, score, version=V7_1_R9)
        key = digest([input_key, candidate])
        for version, check in checks.items():
            actual = decide(article, candidate, rec, check)
            outcomes[version][actual] += 1
            if key not in seen:
                unique[version][actual] += 1
        seen.add(key)
    return dict(
        paired_hypotheses=len(paired),
        reproduction=reproduction,
        paired_stops=stopped,
        singleton_directions=len(singletons),
        singleton_stops=outcomes,
        distinct_singletons=len(seen),
        distinct_stops=unique,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--archive", required=True)
    prepare.add_argument("--out", required=True)
    execute = sub.add_parser("run")
    for arg in ("inputs", "reference", "reference-sha256", "nli", "citation", "out"):
        execute.add_argument("--" + arg, required=True)
    args = p.parse_args()
    if args.command == "prepare":
        reference = reference_from_archive(args.archive)
        with open(args.out, "x", encoding="utf-8", newline="\n") as out:
            out.write(canonical(reference) + "\n")
        print(hash_file(args.out))
    else:
        import torch
        import transformers

        if hash_file(args.reference) != args.reference_sha256:
            raise ValueError("reference_hash_mismatch")
        gpu = torch.cuda.get_device_name(0)
        if "RTX 4070" not in gpu:
            raise ValueError("expected_rtx_4070")
        paired, singletons = collect_trials(args.inputs, read_json(args.reference))
        score = load_score(args.nli, args.citation)
        result = run(paired, singletons, score)
        result.update(
            gpu=gpu,
            cuda=torch.version.cuda,
            torch=torch.__version__,
            transformers=transformers.__version__,
            input_hash=hash_file(args.inputs),
            reference_hash=args.reference_sha256,
            runner_hash=hash_file(Path(__file__)),
        )
        with open(args.out, "x", encoding="utf-8", newline="\n") as out:
            out.write(canonical(result) + "\n")
        print(canonical(result))
