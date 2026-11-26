"""Select a reproducible implementation sample from AI-Hub Training only."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

from clue.core import canonical, digest, text_hash, write_json

TOPIC = re.compile(
    r"주식|증권|코스피|코스닥|상장지수|배당금|주주총회|공모주|영업이익|순이익|투자유치|투자 유치|유상증자|기준금리|원[·/]달러|환율|정책금리|주택담보대출|국채|연방준비제도|비트코인|가상자산|(?<![A-Za-z])(?:ETF|IPO|M&A|FOMC)(?![A-Za-z])"
)
S1S2 = re.compile(r"증권|파생|금융|가상화폐|재테크|은행|국제경제|건설/부동산")


def tokens(text):
    words = unicodedata.normalize("NFC", text).split()
    return set(zip(words, words[1:], words[2:], words[3:], words[4:]))


def same_group(x, y):
    return bool(x and y) and len(x & y) / min(len(x), len(y)) >= 0.80


def reserved(path):
    with ZipFile(path) as z:
        entry = next(n for n in z.namelist() if n.endswith("/articles.jsonl"))
        return [
            json.loads(line)["body"]
            for line in z.read(entry).splitlines()
            if line.strip()
        ]


def members(root, category, part, distorted, seed):
    names = [
        f"TL_Part{part}_{kind}_{category}"
        for kind in (
            ["Clickbait_Auto", "Clickbait_Direct"]
            if distorted
            else ["NonClickbait_Auto"]
        )
    ]
    ranked = []
    for name in names:
        folder = root / name
        if folder.is_dir():
            for p in folder.rglob("*.json"):
                ranked.append((digest([seed, name, p.name]), p, None))
        elif folder.with_suffix(".zip").exists():
            arc = folder.with_suffix(".zip")
            with ZipFile(arc) as z:
                for entry in z.namelist():
                    if entry.endswith(".json"):
                        ranked.append(
                            (digest([seed, name, Path(entry).name]), arc, entry)
                        )
        else:
            raise ValueError(f"Missing Training label group {name}")
    return sorted(ranked, key=lambda r: r[0])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--training-labels", type=Path, required=True)
    p.add_argument("--exclude-eval-zip", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", default="clue-v33-engineering-20261126")
    args = p.parse_args()
    if "Training" not in args.training_labels.parts:
        p.error("use Training for this development sample")
    excluded = reserved(args.exclude_eval_zip)
    if len(excluded) != 40:
        raise ValueError("expected 40 reserved article bodies")
    blocks = [tokens(body) for body in excluded]
    identities = {text_hash(body) for body in excluded}
    args.out.mkdir(parents=True, exist_ok=False, mode=0o700)
    articles = []
    labels = []
    strata = Counter()
    for code in ("EC", "IS", "GB"):
        for part in (1, 2):
            for changed in (False, True):
                count = 0
                for _, path, entry in members(
                    args.training_labels, code, part, changed, args.seed
                ):
                    if entry:
                        with ZipFile(path) as z:
                            record = json.loads(z.read(entry))
                    else:
                        record = json.loads(path.read_bytes())
                    s, l = record["sourceDataInfo"], record["labeledDataInfo"]
                    original, title = s["newsContent"], s["newsTitle"]
                    hits = TOPIC.findall(original)
                    if not (
                        TOPIC.search(title)
                        or len(hits) >= 2
                        or hits
                        and S1S2.search(s["newsSubcategory"])
                    ):
                        continue
                    if part == 1:
                        headline, body = l["newTitle"], original
                    else:
                        headline = title
                        body = "\n".join(
                            x["sentenceContent"]
                            for x in sorted(
                                l["processSentenceInfo"],
                                key=lambda x: int(x["sentenceNo"]),
                            )
                        )
                    if not headline or not 240 <= len(body) <= 3200:
                        continue
                    grams = [tokens(original), tokens(body)]
                    hashes = {text_hash(original), text_hash(body)}
                    if identities & hashes or any(
                        same_group(g, old) for g in grams for old in blocks
                    ):
                        continue
                    if (l["clickbaitClass"] == 0) != changed:
                        raise ValueError("stratum label mismatch")
                    key = f"DEV33-{len(articles) + 1:03d}"
                    articles.append(
                        dict(
                            case_id=key,
                            title=headline,
                            body=body,
                            version=digest([headline, body]),
                            local_inference=True,
                            quotation=False,
                        )
                    )
                    labels.append(
                        dict(
                            case_id=key,
                            group=text_hash(original),
                            news_id=s["newsID"],
                            domain=code,
                            part=part,
                            changed=changed,
                            split=("calibration", "selection", "check")[count],
                            original_title=title,
                            source=(
                                path.name + "/" + entry
                                if entry
                                else str(path.relative_to(args.training_labels))
                            ),
                        )
                    )
                    identities.update(hashes)
                    blocks.extend(grams)
                    count += 1
                    strata[
                        f"{code}-P{part}-" + ("changed" if changed else "control")
                    ] += 1
                    if count == 3:
                        break
                if count != 3:
                    raise ValueError(
                        f"insufficient candidates in {code}, P{part}, {changed}"
                    )
    for name, items in [("articles", articles), ("references", labels)]:
        (args.out / (name + ".jsonl")).write_text(
            "".join(canonical(r) + "\n" for r in items)
        )
    write_json(
        args.out / "manifest.json",
        dict(
            seed=args.seed,
            strata=dict(strata),
            groups=len(labels),
            reserved_bodies=len(excluded),
            sample_digest=digest(articles),
            reference_digest=digest(labels),
            group_rule="NFC whitespace SHA-256 and 5-word containment >=0.80 on original/effective text",
            selection="Training original headline/body, targeted Tier 1/2 topic subset, effective text for inference, 240..3200 chars",
            use="engineering development only; all groups exposed; no public quotation",
        ),
    )
    print(
        json.dumps(
            {"groups": len(labels), "strata": len(strata), "reserved": len(excluded)}
        )
    )


if __name__ == "__main__":
    main()
