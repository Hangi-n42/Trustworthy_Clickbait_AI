"""Prepare known exposure signatures and compare a holdout only after policy lock."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import unicodedata

from clue.core import canonical, digest, text_hash, validate_article
from tools.pareto_study.inputs import hashed, read_lines, save_bytes, unique_index

SEALED = "bd967efa3d0b97ac2600fc01037bda6c7989455602196559dc98fb54180266c5"
SCOPES = ("calibration", "selection", "study106", "study108_heldout", "study110_heldout")


def word_signatures(body):
    # The source selection audit uses NFC + casefold, whitespace tokens,
    # contiguous five-word sets, then intersection / smaller set >= 0.80.
    words = unicodedata.normalize("NFC", body).casefold().split()
    return {sha256(" ".join(words[i:i+5]).encode()).hexdigest() for i in range(len(words) - 4)}


def prepare(inputs, study106, study108, study110, reserve, preaudit, out):
    sources = {}
    files = {}

    def load(path):
        data = path.read_bytes()
        files[str(path)] = hashed(data)
        return read_lines(data) if path.suffix == ".jsonl" else json.loads(data)

    def add(scope, original, body):
        effective = text_hash(body)
        # Every article used here is P1 and has its source body. Fail if that
        # changes: a different effective body needs its own original signatures.
        if original != effective:
            raise ValueError("unavailable_original_body")
        if original not in sources:
            sources[original] = {"original": original, "effective": effective,
                                 "five_word_hashes": sorted(word_signatures(body)), "scopes": []}
        if scope not in sources[original]["scopes"]:
            sources[original]["scopes"].append(scope)

    for split in ("calibration", "selection"):
        arts = unique_index(load(inputs / "inputs" / (split + "_300.articles.jsonl")))
        groups = unique_index(load(inputs / "references" / (split + "_groups.jsonl")))
        if set(arts) != set(groups):
            raise ValueError("unmatched_originals")
        for cid, a in arts.items():
            if groups[cid]["version"] != a["version"]:
                raise ValueError("version_mismatch")
            add(split, groups[cid]["original_group"], a["body"])
    s106 = load(study106 / "groups.json")
    by_body = {text_hash(row["body"]): row["body"] for row in load(study106 / "inputs.jsonl")}
    if set(by_body) != {row["effective_hash"] for row in s106.values()}:
        raise ValueError("metamorphic_inputs_do_not_match_group_manifest")
    for row in s106.values():
        add("study106", row["original_group"], by_body[row["effective_hash"]])
    for scope, path in (("study108", study108), ("study110", study110)):
        arts = unique_index(load(path / "articles.jsonl"))
        cases = unique_index(load(path / "cases.json")["cases"])
        if set(arts) != set(cases):
            raise ValueError("unmatched_study_titles")
        for cid, case in cases.items():
            a = arts[cid]
            is_new = case["cohort"] == "heldout"
            source_id = case["group"]
            # The #110 replay uses its #106 article ID as the group key.
            if not is_new and source_id in s106:
                source_id = s106[source_id]["original_group"]
            if case.get("version") != a["version"] or text_hash(a["body"]) != source_id:
                raise ValueError("study_article_version_or_group_mismatch")
            tag = scope + ("_heldout" if is_new else "_regression")
            if not is_new and "study106" not in sources.get(source_id, {}).get("scopes", []):
                raise ValueError("unaccounted_regression_group")
            add(tag, source_id, a["body"])
    grouped = {k: {s["original"] for s in sources.values() if k in s["scopes"]} for k in SCOPES}
    sizes = {k: len(v) for k, v in grouped.items()}
    if tuple(sizes[k] for k in SCOPES) != (300, 300, 25, 14, 13):
        raise ValueError("unexpected_group_denominators")
    reserved = {r["original_group"] for r in load(reserve)["groups"]}
    prior = load(preaudit)
    if len(reserved) != prior["previous_model_study_reserve"]:
        raise ValueError("reserve_count_mismatch")
    index_file = out / "prior_source_signatures.json"
    data = (canonical(sorted(sources.values(), key=lambda r: r["original"])) + "\n").encode()
    save_bytes(index_file, data)
    summary = {
        "schema": "clue-pareto-unsealed-exposure-audit-v1", "inputs_sha256": files,
        "source_signatures_sha256": hashed(data), "counts": sizes,
        "distinct_indexed_groups": len(sources),
        "calibration_selection_intersection": len(grouped["calibration"] & grouped["selection"]),
        "overlap_with_calibration": {s: len(grouped[s] & grouped["calibration"]) for s in SCOPES[2:]},
        "overlap_with_selection": {s: len(grouped[s] & grouped["selection"]) for s in SCOPES[2:]},
        "metamorphic_source_union": len(set.union(*(grouped[s] for s in SCOPES[2:]))),
        "distinct_regressions_already_in_study106": {
            tag: sum(tag + "_regression" in r["scopes"] for r in sources.values())
            for tag in ("study108", "study110")},
        "historical_freeze": {"as_of": prior["as_of"], "prior35": prior["prev35_recovered"],
                              "prior_reserved": len(reserved),
                              "study108_in_reserved": len(reserved & grouped["study108_heldout"]),
                              "study110_in_reserved": len(reserved & grouped["study110_heldout"])},
        "untested_before_lock": "later groups vs unseen sealed set; subsequent comparison only after lock",
        "limits": "Historical 1040 different groups rely on prior freeze audit. Unknown off-device access, undisclosed exposures and distinct texts on the same event are not proved disjoint."}
    save_bytes(out / "prelock_exposure.json", (canonical(summary) + "\n").encode())
    return summary


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for child in value:
            yield from strings(child)
    elif isinstance(value, dict):
        for child in value.values():
            yield from strings(child)


def check(index, sources, sealed_path, expected_sealed, freeze_path, expected_freeze, output):
    # Verify the caller's immutable receipt and sealed input commitment before
    # touching the sealed bytes, including for a digest-mismatch invocation.
    freeze = freeze_path.read_bytes()
    if not (expected_sealed == SEALED and hashed(freeze) == expected_freeze
            and expected_sealed in set(strings(json.loads(freeze)))):
        raise ValueError("supply_exact_second_freeze_and_precommitted_sealed_sha256")
    index_data = sources.read_bytes()
    if hashed(index_data) != json.loads(index.read_bytes())["source_signatures_sha256"]:
        raise ValueError("wrong_prior_exposure_index")
    data = sealed_path.read_bytes()
    if hashed(data) != expected_sealed:
        raise ValueError("sealed_commitment_mismatch")
    rows = list(unique_index(read_lines(data)).values())
    if len(rows) != 300:
        raise ValueError("wrong_sealed_group_count")
    known = json.loads(index_data)
    grams_to_source = defaultdict(list)
    for i, prior in enumerate(known):
        for g in prior["five_word_hashes"]:
            grams_to_source[g].append(i)
    seen = set()
    counts = {s: Counter() for s in (*SCOPES, "union")}
    matches = []
    for a in rows:
        validate_article(a)
        h = text_hash(a["body"])
        if h in seen or a["version"] != digest([a["title"], a["body"]]):
            raise ValueError("sealed_input_group_or_version_mismatch")
        seen.add(h)
        gs = word_signatures(a["body"])
        # No original body accompanies the blinded holdout. Its P1 construction
        # and its 300 unique body hashes are recorded; never derive human labels.
        common = Counter(i for g in gs for i in grams_to_source[g])
        flags = defaultdict(set)
        for i, prior in enumerate(known):
            kinds = set()
            if h == prior["effective"]:
                kinds.add("exact_effective")
            if h == prior["original"]:
                kinds.add("exact_original")
            denominator = min(len(gs), len(prior["five_word_hashes"]))
            if denominator and 5 * common[i] >= 4 * denominator:
                kinds.add("five_word_containment")
            if not kinds:
                continue
            for scope in ("union", *(s for s in prior["scopes"] if s in SCOPES)):
                flags[scope].update(kinds)
        for scope, kinds in flags.items():
            counts[scope].update(kinds)
            counts[scope]["any_match"] += 1
            if kinds == {"five_word_containment"}:
                counts[scope]["near_only"] += 1
        if flags:
            matches.append({"case_id": a["case_id"], "version": a["version"],
                            "matched_scopes": {k: sorted(v) for k, v in flags.items()}})
    metrics = ("exact_original","exact_effective","five_word_containment","near_only","any_match")
    result = {"schema": "clue-postlock-source-overlap-v1", "articles": len(rows),
              "sealed_sha256": expected_sealed, "second_freeze_sha256": expected_freeze,
              "source_signatures_sha256": hashed(index_data),
              "by_scope": {k:{m:counter[m] for m in metrics} for k,counter in counts.items()},
              "unmatched": len(rows)-len(matches),
              "limits":"Text-group overlap only. Different reporting on one event, private off-device exposure and human accuracy unmeasured."}
    save_bytes(output / "overlap_cases.private.json", (canonical(matches) + "\n").encode())
    save_bytes(output / "overlap_summary.json", (canonical(result) + "\n").encode())
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="task", required=True)
    before = subs.add_parser("prepare")
    for name in ("inputs", "study106", "study108", "study110", "reserve", "preaudit", "out"):
        before.add_argument("--" + name, type=Path, required=True)
    after = subs.add_parser("check-after-lock")
    for name in ("index", "sources", "sealed-path", "freeze-path", "output"):
        after.add_argument("--" + name,type=Path,required=True)
    for name in ("expected-sealed", "expected-freeze"):
        after.add_argument("--" + name,required=True)
    args=vars(parser.parse_args())
    task=args.pop("task")
    if task == "prepare":
        prepare(**args)
    else:
        check(**args)


if __name__ == "__main__":
    main()
