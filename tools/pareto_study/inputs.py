"""Prepare only the two unsealed #35 inputs and independent reference ledgers."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
from zipfile import ZipFile

from clue.core import canonical, digest, strict_json, text_hash, validate_article


def read_lines(data):
    return [strict_json(line) for line in data.splitlines() if line.strip()]


def hashed(data):
    return sha256(data).hexdigest()


def save_bytes(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists():
        if hashed(path.read_bytes()) != hashed(data):
            raise ValueError(f"refuse to replace a different file: {path}")
        return
    with path.open("xb") as dest:
        dest.write(data)


def save_rows(path, rows):
    save_bytes(path, "".join(canonical(row) + "\n" for row in rows).encode())


def unique_index(rows):
    out = {row["case_id"]: row for row in rows}
    if len(out) != len(rows):
        raise ValueError("nonunique case id")
    return out


def select_targets(bundle, public, out):
    inputs, ledgers, facts = {}, {}, {}
    with ZipFile(bundle) as z:
        # This is the original non-sealed handoff. Never open any sealed input,
        # source label or stored model result to construct the model input.
        ledger = strict_json(z.read("group_hash_ledger.json"))
        for split in ("calibration", "selection"):
            name = f"{split}_300.articles.jsonl"
            data = z.read("inference_NO_LABELS/" + name)
            records = read_lines(data)
            expected = public["splits"][split]
            keyed = unique_index(records)
            groups = unique_index(ledger[split])
            if (digest(records) != expected["articles_digest"] or len(keyed) != 300
                    or set(keyed) != set(groups)
                    or len({x["original_group"] for x in groups.values()}) != len(groups)):
                raise ValueError(f"split identity mismatch: {split}")
            for cid, a in keyed.items():
                validate_article(a)
                g = groups[cid]
                if not (a["version"] == digest([a["title"], a["body"]]) == g["version"]
                        and text_hash(a["body"]) == g["effective_hash"] == g["original_group"]
                        and a["local_inference"] and not a["quotation"]):
                    raise ValueError(f"version, original or rights mismatch: {cid}")
            inputs[split], ledgers[split] = keyed, groups
            save_bytes(out / "inputs" / name, data)
            save_rows(out / "references" / (split + "_groups.jsonl"), groups.values())
            facts[split] = {"records": len(records), "sha256": hashed(data),
                            "canonical_digest": digest(records), "local_inference": 300,
                            "quotation": 0}
    if ({r["original_group"] for r in ledgers["calibration"].values()}
            & {r["original_group"] for r in ledgers["selection"].values()}):
        raise ValueError("original group crosses calibration and selection")
    return inputs, ledgers, facts


def source_labels(records, groups, label_dir, out):
    # The exact effective title AND body must identify one P1 record. No other
    # split's label is joined here and no unmatched source text is retained.
    targets = {(a["title"], a["body"]): a for a in records.values()}
    hits = defaultdict(list)
    strata = Counter()
    archives = {}
    for category in ("EC", "IS", "GB"):
        for kind in ("Clickbait_Auto", "Clickbait_Direct", "NonClickbait_Auto"):
            archive = label_dir / f"VL_Part1_{kind}_{category}.zip"
            archives[archive.name] = hashed(archive.read_bytes())
            with ZipFile(archive) as z:
                for name in z.namelist():
                    if not name.endswith(".json"):
                        continue
                    raw = json.loads(z.read(name))
                    src, lab = raw["sourceDataInfo"], raw["labeledDataInfo"]
                    a = targets.get((lab["newTitle"], src["newsContent"]))
                    if a is None:
                        continue
                    if not (src["partNum"] == "P1" and type(lab["clickbaitClass"]) is int
                            and lab["clickbaitClass"] in (0, 1)
                            and (lab["clickbaitClass"] == 0) == (kind != "NonClickbait_Auto")):
                        raise ValueError("source split or label contradicts archive")
                    changed = lab["clickbaitClass"] == 0
                    cid = a["case_id"]
                    hits[cid].append({"case_id": cid, "split": "calibration", "part": 1,
                                      "changed": changed, "group": groups[cid]["original_group"],
                                      "version": a["version"], "news_id": src["newsID"],
                                      "category": category, "archive": archive.name, "member": name,
                                      "source_clickbait_class": lab["clickbaitClass"]})
                    strata[(category, changed)] += 1
    if set(hits) != set(records) or any(len(v) != 1 for v in hits.values()):
        raise ValueError("calibration sources missing or ambiguous")
    if any(strata[category, c] != target for category, target in (("EC", 90), ("IS", 30), ("GB", 30))
           for c in (False, True)):
        raise ValueError("unexpected calibration strata")
    save_rows(out / "references" / "calibration.jsonl", [hits[k][0] for k in sorted(hits)])
    return {"status": "exact effective title and body; unique source match", "matched": len(hits),
            "changed": 150, "control": 150, "archives_sha256": archives}


def human_labels(articles, groups, merged_file, blind_files, c5_files, out):
    merged = unique_index(read_lines(merged_file.read_bytes()))
    blinds = unique_index([r for p in blind_files for r in read_lines(p.read_bytes())])
    old_c5 = unique_index([r for p in c5_files for r in read_lines(p.read_bytes())])
    if set(merged) != set(blinds) or set(merged) != set(old_c5) or len(merged) != 30:
        raise ValueError("unaligned human reference sheets")
    answers = []
    for cid, row in sorted(merged.items()):
        a, b, c5 = articles[cid], blinds[cid], old_c5[cid]
        if not (row["version"] == b["version"] == c5["version"] == a["version"]
                and row["group"] == groups[cid]["original_group"]
                and b["actor"] == row["h_actor"] != row["c5_actor"] == c5["actor"]
                and (b.get("h_blind") is True or b.get("h_blind_confirmed") is True)
                and c5["c5_locked_before_ai"] is True
                and b["y_p1"] in ("O", "X") and int(b["y_p1"] == "O") == row["y"]
                and b["istar"] == row["istar"] in (1, 2, 3)):
            raise ValueError("human reference or provenance mismatch: " + cid)
        answers.append({k: row[k] for k in ("case_id", "version", "group", "y", "istar")})
    save_rows(out / "references" / "selection_human30.jsonl", answers)
    classes = Counter("normal" if not r["y"] else "high" if r["istar"] >= 2 else "low" for r in answers)
    if classes != {"normal": 16, "high": 10, "low": 4}:
        raise ValueError("unreconciled initial route risk denominators")
    return {"reader_route_reference": dict(classes), "n": len(answers),
            "reference_origin": "original two blind h sheets plus locked #35 merged file; same article version",
            "old_c5_verified_distinct_actor": len(old_c5), "current_output_bound_c5": 0,
            "reason": "Old CRT and score/quote review references do not bind this run or its exact candidate and version.",
            "old_c5_crts": dict(Counter(r["crt_id"] for r in old_c5.values())),
            "source_file_sha256": {p.name: hashed(p.read_bytes()) for p in [merged_file, *blind_files, *c5_files]}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("handoff", "public", "label-dir", "merged", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("blind", "c5"):
        parser.add_argument("--" + name, nargs=2, type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    inputs, groups, facts = select_targets(args.handoff, strict_json(args.public.read_bytes()), args.out)
    audit = {"handoff_sha256": hashed(args.handoff.read_bytes()),
             "public_evidence_sha256": hashed(args.public.read_bytes()), "splits": facts,
             "calibration_source": source_labels(inputs["calibration"], groups["calibration"], args.label_dir, args.out),
             "selection_reference": human_labels(inputs["selection"], groups["selection"], args.merged,
                                                args.blind, args.c5, args.out)}
    save_bytes(args.out / "references" / "input_audit.json", (canonical(audit) + "\n").encode())


if __name__ == "__main__":
    main()
