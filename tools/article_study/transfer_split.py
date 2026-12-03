"""Freeze economic and policy groups from the KorNLI development split, excluding the full prior test split."""

import argparse, csv, hashlib, re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from clue.core import canonical, sentences

p = argparse.ArgumentParser(description=__doc__)
for flag in ("source", "previous-source", "out"):
    p.add_argument("--" + flag, type=Path, required=True)
args = p.parse_args()


def read(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError("unexpected_KorNLI_source")
    with path.open(encoding="utf-8") as file:
        return list(csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE))


data = read(
    args.source, "821fb1c1c2e538ac2724a6132da36ffa379eb9a542ceb89243b3cf711377382c"
)
old = read(
    args.previous_source,
    "0db53cf8e182283a0d0404ec3fe1b15d1e29236d23d22082dc20d43067254b3e",
)
normalize = lambda t: "".join(t.split()).lower()
prior = {normalize(r["sentence1"]) for r in old}
topics = re.compile(
    "경제|사업|투자|기업|산업|금융|은행|매출|수출|시장|금리|고용|예산|소비|노동|정부|정책|주식|증권|채권|무역|공시|임금|연금|보조금"
)
pool = defaultdict(list)
for i, row in enumerate(data):
    text = row["sentence1"]
    k = normalize(text)
    if k not in prior and topics.search(text) and len(sentences(text)) == 1:
        pool[k].append(i)
chosen = []
for t in sorted(
    pool,
    key=lambda v: hashlib.sha256(("clue-article65-KorNLI-dev" + v).encode()).digest(),
):
    ids = pool[t]
    if len(ids) != 3 or len({data[i]["gold_label"] for i in ids}) != 3:
        continue
    if any(
        2 * min(len(t), len(x)) / (len(t) + len(x)) >= 0.82
        and SequenceMatcher(None, t, x, autojunk=False).ratio() >= 0.82
        for x in prior.union(chosen)
    ):
        continue
    chosen.append(t)
    if len(chosen) == 30:
        break
if len(chosen) < 10:
    raise ValueError("insufficient_fresh_groups")
refs = {}
args.out.mkdir(mode=0o700, exist_ok=False)
with (args.out / "unseen-controls.jsonl").open("x") as w:
    for t in chosen:
        for i in pool[t]:
            row = data[i]
            case = f"KorNLI-dev-{i}"
            a = dict(
                case_id=case,
                version="1",
                title=row["sentence2"],
                body=row["sentence1"],
                local_inference=True,
                quotation=False,
            )
            for role, label in (
                ("support", "entailment"),
                ("counter", "contradiction"),
            ):
                case_role = case + "-" + role
                c = dict(claim=a["title"], reason="context", support=[], counter=[])
                c[role] = [1]
                w.write(canonical(dict(id=case_role, article=a, candidate=c)) + "\n")
                refs[case_role] = row["gold_label"] == label
(args.out / "unseen-ref.json").write_text(canonical(refs))
print(
    len(chosen),
    "unseen premises,",
    len(refs) // 2,
    "labeled pairs,",
    len(prior),
    "prior test premises excluded",
)
