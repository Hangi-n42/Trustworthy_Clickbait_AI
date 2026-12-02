"""Compare the old and frozen release outputs on exactly the same input versions."""

import argparse
from collections import Counter

from clue.core import canonical, rows

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--old", required=True)
p.add_argument("--new", required=True)
args = p.parse_args()


def load(path):
    rec = list(rows(path))
    result = {r["case_id"]: r for r in rec}
    if len(rec) != len(result) or not rec:
        raise ValueError("duplicate_or_empty")
    return result


old, new = load(args.old), load(args.new)
if old.keys() != new.keys():
    raise ValueError("unmatched_articles")
pairs = Counter()
for case, r in new.items():
    o = old[case]
    if o["article_hash"] != r["article_hash"]:
        raise ValueError("mismatched_input_version")
    if o["fingerprint"] == r["fingerprint"]:
        raise ValueError("unchanged_configurations")
    a, b = ("verified" if x["preview"] else "held" for x in (o, r))
    pairs[a + "_to_" + b] += 1
print(canonical(dict(total=len(new), paired=pairs)))
