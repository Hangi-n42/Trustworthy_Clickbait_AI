"""Write the self-contained synthetic investment probes and keep references out of model input."""

import argparse
from pathlib import Path

from clue.core import canonical, digest, read_json

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--out", required=True, type=Path)
dest = p.parse_args().out
dest.mkdir(parents=True, exist_ok=False)
data = read_json(Path(__file__).with_name("synthetic_probes.json"))
articles = data["articles"]
for suite, checks in data["suites"].items():
    with (dest / (suite + "-controls.jsonl")).open("x") as f:
        for item in checks:
            a = articles[item["case"]]
            c = dict(
                claim=a["title"],
                reason="context",
                support=item["support"],
                counter=item["counter"],
            )
            f.write(canonical(dict(id=item["id"], article=a, candidate=c)) + "\n")
    (dest / (suite + "-ref.json")).write_text(
        canonical({i["id"]: i["expected"] for i in checks})
    )
# The same source drives both reader-path regressions and actual A100 NLI checks.
event_ref = {}
with (dest / "event-controls.jsonl").open("x") as f:
    for item in data["same_event"]:
        case, title, text = item["case_id"], item["title"], item["quote"]
        a = dict(
            case_id=case,
            title=title,
            body=text,
            version=digest([title, text]),
            local_inference=True,
            quotation=True,
        )
        c = dict(claim=title, support=[], counter=[], reason="context")
        c[item.get("role", "counter")] = [1]
        f.write(canonical(dict(id=case, article=a, candidate=c)) + "\n")
        event_ref[case] = item["error"] is None
(dest / "event-ref.json").write_text(canonical(event_ref))
with (dest / "controls.jsonl").open("x") as f:
    for case in data["generation_order"]:
        f.write(canonical(articles[case]) + "\n")
new_version = dict(articles["LAB-revision"], case_id="LAB-loan")
(dest / "correction.jsonl").write_text(canonical(new_version) + "\n")

tail, ref = [], {}
for pair in data["tail_pairs"]:
    for label, ending in enumerate(("faithful", "distorted")):
        case = "TAIL-" + pair["id"] + "-" + ending
        body = pair["opening"] + "\n" + pair[ending]
        tail.append(
            dict(
                case_id=case,
                title=pair["title"],
                body=body,
                version=digest([pair["title"], body]),
                local_inference=True,
                quotation=True,
            )
        )
        ref[case] = label
(dest / "tail.jsonl").write_text("".join(canonical(row) + "\n" for row in tail))
(dest / "tail-ref.json").write_text(canonical(ref))
