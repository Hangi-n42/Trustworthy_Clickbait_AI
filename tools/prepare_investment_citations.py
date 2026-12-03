"""Rebuild the frozen #51 contrasts and Korean XNLI transfer inputs by source row."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path


FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "docs/final_round/evidence/investment_citation_inputs.json"
)


def entry(case_id, title, body, nominations):
    return {
        "id": case_id,
        "article": dict(
            case_id=case_id,
            version="1",
            title=title,
            body=body,
            local_inference=True,
            quotation=False,
        ),
        "candidate": dict(
            claim=title, support=nominations, counter=[], reason="context"
        ),
    }


def prepare(tsv, out):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if sha256(tsv.read_bytes()).hexdigest() != fixture["xnli_file_sha256"]:
        raise ValueError("unexpected_xnli_source")
    with tsv.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    controls = []
    control_ref = {}
    for c in fixture["controls"]:
        controls.append(entry(c["id"], c["title"], c["body"], c["support"]))
        control_ref[c["id"]] = c["expected"]
    transfer = []
    transfer_ref = {}
    for i in fixture["xnli_zero_based_rows"]:
        row = rows[i]
        key = f"xnli-{i}"
        transfer.append(entry(key, row["sentence2"], row["sentence1"], [1]))
        transfer_ref[key] = row["gold_label"]
    out.mkdir(parents=True, exist_ok=False)
    for name, value in (
        ("controls", controls),
        ("control_ref", control_ref),
        ("transfer", transfer),
        ("transfer_ref", transfer_ref),
    ):
        (out / f"{name}.json").write_text(
            json.dumps(value, sort_keys=True, ensure_ascii=False), encoding="utf-8"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xnli_tsv", type=Path)
    parser.add_argument("new_output_directory", type=Path)
    args = parser.parse_args()
    prepare(args.xnli_tsv, args.new_output_directory)
