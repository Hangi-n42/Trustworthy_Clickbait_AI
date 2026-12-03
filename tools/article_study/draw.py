import argparse
import json
import random
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

parser = argparse.ArgumentParser(
    description="Draw disjoint P1 investment-news groups. Keep source texts and references private."
)
parser.add_argument(
    "--data-root", required=True, type=Path, help="Directory containing 146.*"
)
parser.add_argument(
    "--prior-exposure",
    required=True,
    type=Path,
    help="JSONL of previously seen title/body pairs, including development and prior reviews.",
)
parser.add_argument("--out", required=True, type=Path)
parser.add_argument(
    "--follow-up",
    action="store_true",
    help="Draw one new confirmation set, excluding all prior article texts supplied in --prior-exposure.",
)
args = parser.parse_args()
seed = "clue-article-study-pointer-v1" if args.follow_up else "clue-article-study-v1"
sizes = {"confirm": 96} if args.follow_up else {"cal": 64, "select": 64, "confirm": 96}
data = args.data_root
out = args.out
out.mkdir(parents=True, exist_ok=False, mode=0o700)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from select_investment_dev import S1S2, TOPIC

from clue.core import canonical, digest


def norm(t):
    return " ".join(unicodedata.normalize("NFC", t).lower().split())


def grams(t):
    w = norm(t).split()
    return set(zip(w, w[1:], w[2:], w[3:], w[4:]))


def load(p):
    return json.loads(p.read_text())


def dump(p, rs):
    p.write_text("".join(canonical(r) + "\n" for r in rs))


# Treat all eligible Validation source texts as exclusions, without loading sealed labels or keyed outcomes.
root = next(data.glob("146*/01*"))
labels = next((root / "Training").glob("*라벨*"))


def previous():
    with args.prior_exposure.open(encoding="utf-8") as handle:
        for line in handle:
            a = json.loads(line)
            yield a["title"], a["body"]
    for f in sorted((root / "Validation").glob("*원천*/*.zip")):
        if f.stem.split("_")[-1] not in ("EC", "IS", "GB"):
            continue
        with ZipFile(f) as z:
            for name in z.namelist():
                if name.endswith(".json"):
                    a = json.loads(z.read(name))["sourceDataInfo"]
                    yield a["newsTitle"], a["newsContent"]


kinds = ["NonClickbait_Auto", "Clickbait_Direct", "Clickbait_Auto"]
candidates = []
for kind in kinds:
    files = sorted(
        f
        for cat in ("EC", "IS", "GB")
        for f in (labels / f"TL_Part1_{kind}_{cat}").rglob("*.json")
    )
    rng = random.Random(seed + ":" + kind)
    rng.shuffle(files)
    prior_count = len(candidates)
    for p in files:
        d = load(p)
        a = d["sourceDataInfo"]
        l = d["labeledDataInfo"]
        body = a["newsContent"]
        t = l["newTitle"]
        if not (
            t
            and 240 <= len(body) <= 3200
            and (
                TOPIC.search(a["newsTitle"])
                or len(TOPIC.findall(body)) >= 2
                or TOPIC.search(body)
                and S1S2.search(a["newsSubcategory"])
            )
        ):
            continue
        if (l["clickbaitClass"] == 0) != (kind != "NonClickbait_Auto"):
            raise ValueError("label")
        candidates.append((a, l, kind, str(p.relative_to(labels))))
        if len(candidates) - prior_count == 190:
            break
print("candidate count", len(candidates), flush=True)
inv = defaultdict(set)
names = defaultdict(set)
sets = []
bad = set()
for j, (a, l, k, _) in enumerate(candidates):
    g = grams(a["newsContent"])
    sets.append(g)
    for h in g:
        inv[h].add(j)
    for t in (a["newsTitle"], l["newTitle"]):
        names[norm(t)].add(j)


def overlaps(t, body):
    g = grams(body)
    counts = Counter(j for h in g for j in inv.get(h, ()))
    return names.get(norm(t), set()) | {
        j for j, v in counts.items() if v >= 0.8 * min(len(g), len(sets[j]))
    }


n = 0
for title, body in previous():
    n += 1
    bad.update(overlaps(title, body))
pools = {k: [] for k in kinds}
for j, (a, l, k, p) in enumerate(candidates):
    if j in bad:
        continue
    pools[k].append((a, l, p))
    bad.update(overlaps(a["newsTitle"], a["newsContent"]))
    bad.update(names[norm(l["newTitle"])])
print(
    "exclusion source count",
    n,
    "eligible",
    {k: len(v) for k, v in pools.items()},
    flush=True,
)
exclusion_count = n
meta = []
manifest = {}
for split, n in sizes.items():
    rs = []
    for k, size in zip(kinds, [n // 2, n // 4, n // 4]):
        if len(pools[k]) < size:
            raise ValueError(f"insufficient distinct groups for {split}/{k}")
        for i in range(size):
            a, l, p = pools[k].pop(0)
            t = l["newTitle"]
            body = a["newsContent"]
            case_id = "F33-" + digest([split, p])[:13]
            article = dict(
                case_id=case_id,
                title=t,
                body=body,
                version=digest([t, body]),
                local_inference=True,
                quotation=False,
            )
            rs.append(article)
            meta.append(
                dict(
                    case_id=case_id,
                    split=split,
                    y=int(k != kinds[0]),
                    kind=k,
                    group=digest(norm(body)),
                    file=p,
                    article_hash=digest(article),
                )
            )
    rs.sort(key=lambda x: x["case_id"])
    dump(out / (split + ".jsonl"), rs)
    manifest[split] = digest(rs)
dump(out / "gold.jsonl", meta)
(out / "sample-manifest.json").write_text(
    canonical(
        dict(
            inputs=manifest,
            reference=digest(meta),
            exclusion_sources=exclusion_count,
            seed=seed,
            counts=sizes,
        )
    )
)
