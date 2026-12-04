"""Compare four claim/role combinations on identical articles. Outputs are reviewer-only."""

import argparse
from functools import lru_cache
import time

from clue.claim_audit import claim_audit, contrast_checker
from clue.citation import (
    V7_1_R9,
    fixed_record,
    load_citation_models,
    _preview_with_roles,
)
from clue.citation_roles import checked_role
from clue.core import canonical, digest, rows, validate_article
from clue.models import LocalModels, linked_candidate
from clue.citation import parts_of
from clue.selection import choose_evidence


def compare(article, links, score, *, fixed=None):
    validate_article(article)
    if not article["local_inference"]:
        raise ValueError("local_rights_missing")
    parts = parts_of(article["title"])
    legacy = (
        fixed
        if fixed is not None
        else linked_candidate(article, parts, links, nomination_limit=32)
    )
    candidate, record, failure = legacy, None, None
    try:
        if fixed is None:
            candidate, record, log = choose_evidence(article, legacy, score, version=V7_1_R9)
            failure = log.get("stop") or log["original_reason"]
        else:
            record = fixed_record(article, candidate, score, version=V7_1_R9)
    except ValueError as exc:
        failure = str(exc)
    result = {}
    article_hash = digest(article)
    for role_id, check in (("old", checked_role), ("new", contrast_checker(score, version=V7_1_R9))):
        reason = failure
        old = None
        if record is not None:
            try:
                old = _preview_with_roles(
                    article,
                    dict(
                        candidate=candidate,
                        citation_record=record,
                        fingerprint=V7_1_R9 + ":docp1-v1:comparison",
                    ),
                    check,
                )
                reason = None
            except ValueError as exc:
                reason = str(exc)
        result["flat_" + role_id] = {
            "complete": old is not None,
            "reason": reason,
            "coverage": old["coverage"] if old else [],
            "target": digest([article_hash, "flat", candidate]),
            "initial_target": digest([article_hash, "flat", legacy]),
            "examined_citations": {k: candidate[k] for k in ("support", "counter")},
            "initial_citations": {k: legacy[k] for k in ("support", "counter")},
        }
        # Fixed role-labelled rows are one exact claim; multi-claim C5 data without
        # role labels must not be invented to make new-style edges.
        if links is not None:
            try:
                audit = claim_audit(article, links, score, role_check=check, version=V7_1_R9)
                result["linked_" + role_id] = {
                    "complete": audit["complete"],
                    "joint_reason": audit["joint_reason"],
                    "parts": audit["parts"],
                    "target": digest([article_hash, "linked", links]),
                }
            except ValueError as exc:
                result["linked_" + role_id] = {
                    "complete": False,
                    "reason": str(exc),
                    "parts": [],
                }
    return result


def load_score(nli_dir, citation_dir):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    from pathlib import Path
    from clue.models import hash_file
    from clue.core import read_json

    inventory = read_json(
        Path(__file__).resolve().parents[2] / "src/clue/model_files.json"
    )["nli"]
    # Archive-equivalent original MiniLM configuration and weights.
    root = Path(nli_dir)
    if (
        {p.name for p in root.iterdir() if p.is_file()}
        - set(inventory)
        - {"LICENSE", "README.md", ".gitattributes", "download-manifest.json"}
    ):
        raise ValueError("baseline_snapshot_mismatch")
    for filename, expected in inventory.items():
        if hash_file(root / filename) != expected:
            raise ValueError("baseline_snapshot_mismatch")
    m = object.__new__(LocalModels)
    m.torch = torch
    torch.set_num_threads(min(torch.get_num_threads(), 6))
    m.nt = AutoTokenizer.from_pretrained(root, local_files_only=True)
    m.nli = AutoModelForSequenceClassification.from_pretrained(
        root, local_files_only=True
    ).eval()
    return lru_cache(2048)(load_citation_models(citation_dir, "cuda", m.relation))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "out", "nli-dir", "citation-dir"):
        p.add_argument("--" + key, required=True)
    p.add_argument(
        "--ax-dir", help="Generate missing nominations from full articles on CUDA."
    )
    args = p.parse_args()
    score = load_score(args.nli_dir, args.citation_dir)
    ax = LocalModels(args.ax_dir, args.nli_dir, "cuda") if args.ax_dir else None
    with open(args.out, "x") as stream:
        for item in rows(args.input):
            a = item["article"]
            validate_article(a)
            start = time.perf_counter()
            record = dict(
                id=item["id"], article_hash=digest(a), input_hash=digest(item)
            )
            if (
                item.get("source_article_hash", record["article_hash"])
                != record["article_hash"]
            ):
                raise ValueError("article_version_mismatch")
            try:
                if not a["local_inference"]:
                    raise ValueError("local_rights_missing")
                links = item.get("nominations")
                fixed = item.get("fixed")
                if links is None and fixed is None:
                    if not ax:
                        raise ValueError(item.get("hold", "missing_nominations"))
                    trace = {}
                    record["generation"] = trace
                    c = ax.extract_repaired(a, trace)
                    links = dict(reason=c["reason"], links=trace["links"])
                record["nominations"] = links
                record["comparisons"] = compare(a, links, score, fixed=fixed)
            except ValueError as exc:
                record["hold"] = str(exc)
            record["seconds"] = round(time.perf_counter() - start, 6)
            stream.write(canonical(record) + "\n")
            stream.flush()


if __name__ == "__main__":
    main()
