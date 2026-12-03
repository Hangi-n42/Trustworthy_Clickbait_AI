"""Apply the frozen source reader's minimal witnesses to first selections and final previews."""

from collections import Counter
import csv
import hashlib
from itertools import product

from clue.citation import parts_of
from clue.core import digest, sentences, strict_json

AUDIT_SHA256 = "12c958e25ba800fea1e3c1e4db65f0c457892510b8934b742f86a9da33615102"


def load_audit(path, articles):
    if hashlib.sha256(path.read_bytes()).hexdigest() != AUDIT_SHA256:
        raise ValueError("source_audit_hash_mismatch")
    sources = {a["case_id"]: a for a in articles}
    audit = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            cid = row["case_id"]
            article = sources[cid]
            if cid in audit or digest(article) != row["article_hash"]:
                raise ValueError("source_audit_article_mismatch")
            claims = []
            for spec in row["witness"].split(";"):
                if spec in {"n", "?"}:
                    claims.append((spec, []))
                else:
                    role = {"s": "support", "c": "counter"}[spec[0]]
                    options = [set(map(int, opt.split("+"))) for opt in spec[1:].split("/")]
                    claims.append((role, options))
            ids = {s["id"] for s in sentences(article["body"])}
            if (len(claims) != len(parts_of(article["title"]))
                    or any(not option <= ids for _, options in claims for option in options)):
                raise ValueError("source_audit_witness_mismatch")
            audit[cid] = (row["split"], claims)
    return audit


def witness_status(selected, claims):
    """Unlisted alternate citations remain unconfirmed. Question marks exclude a whole-article verdict."""
    parts = []
    for part, (role, options) in enumerate(claims, 1):
        picks = sorted((kind, n) for i, kind, n in selected if i == part)
        if role == "?":
            state = "ambiguous"
        elif role == "n":
            state = "no_link" if not picks else "unconfirmed_link"
        else:
            ids = {n for k, n in picks if k == role}
            other = any(k != role for k, _ in picks)
            if any(ids == opt for opt in options) and not other:
                state = "exact"
            elif any(opt <= ids for opt in options):
                state = "other_role" if other else "contains"
            else:
                state = "unconfirmed"
        parts.append(state)
    return parts


def deletion_outcome(raw, claims, *, complete=True):
    """Can deleting originally proposed links give a bounded, fully substantiated response?"""
    if any(role == "?" for role, _ in claims):
        return "ambiguous"
    requirements = [[{(part, role, n) for n in option} for option in options]
                    for part, (role, options) in enumerate(claims, 1) if role in {"support", "counter"}]
    if not requirements:
        return "no_direct_witness"
    candidates = [set.union(*combo) for combo in product(*requirements)]
    feasible = [c for c in candidates
                if all(len({n for _, k, n in c if k == role}) <= 2 for role in ("support", "counter"))]
    if not feasible:
        return "known_options_need_three_or_more"
    if any(c <= raw for c in feasible):
        return "trim_within_parts" if complete else "missing_empty_part_entry"
    # Keeping a number under the wrong title part is not sufficient. Relinking is a separate action.
    proposed = {(k, n) for _, k, n in raw}
    if any({(k, n) for _, k, n in c} <= proposed for c in feasible):
        return "reassign_known_ids"
    return "known_ids_missing"


def rejected_reply_still_over(text, sentence_count):
    """Diagnostic only. A missing reason or nonstandard fence never becomes an accepted answer."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    try:
        links = strict_json(text)["links"]
        if not isinstance(links, list):
            return None
        numbers = {"support": set(), "counter": set()}
        for link in links:
            for role, seen in numbers.items():
                ids = link[role]
                if not isinstance(ids, list) or any(type(i) is not int or not 1 <= i <= sentence_count for i in ids):
                    return None
                seen.update(ids)
        return any(len(seen) > 2 for seen in numbers.values())
    except (ValueError, KeyError, TypeError):
        return None


def grade_selection(raw, complete, over, preview, claims):
    parts = None if raw is None else witness_status(raw, claims)
    if parts is None:
        status = "invalid_or_no_response"
    elif not complete:
        status = "missing_part"
    elif not raw:
        status = "justified_empty" if all(role == "n" for role, _ in claims) else "empty"
    elif over:
        status = "over_budget"
    elif "ambiguous" in parts:
        status = "ambiguous"
    elif "exact" in parts and all(s in {"exact", "no_link"} for s in parts):
        status = "exact"
    elif all(s in {"exact", "contains", "no_link"} for s in parts):
        status = "witness_with_surplus"
    else:
        status = "unconfirmed"
    return {"status": status, "parts": parts, "complete": complete, "over": over,
            "first": None if raw is None else sorted(raw),
            "deletion": deletion_outcome(raw, claims, complete=complete) if over else None,
            "preview_parts": None if preview is None else witness_status(preview, claims)}


def aggregate(audit, records, scores, profiles, pairs):
    historic = sorted({cid for cid, m in scores["baseline"].items() if m["over_article"]}
                      | {cid for cid, m in scores["roles"].items() if m["over_article"]})
    # Only natural articles were in the original split. Other inputs have constructed references.
    natural = {cid for cid in scores["baseline"] if cid.startswith("SEL35-")}
    ordered = sorted(natural.intersection(historic),
                     key=lambda cid: hashlib.sha256(("issue47-deletion-audit-v1/" + cid).encode()).digest())
    if (len(natural) != 100 or len(ordered) != 54 or set(ordered) != set(audit)
            or {cid for cid, (split, _) in audit.items() if split == "design"} != set(ordered[:12])
            or {cid for cid, (split, _) in audit.items() if split == "audit"} != set(ordered[12:])):
        raise ValueError("over_selection_split_not_reproduced")
    totals, changes = {}, {}
    for name in profiles:
        totals[name] = {}
        for split, ids in (("design", ordered[:12]), ("audit", ordered[12:]), ("guard", natural - set(audit))):
            count = Counter(cases=len(ids))
            for cid in ids:
                count["over"] += scores[name][cid]["over_article"]
                count["verified"] += scores[name][cid]["verified"]
                if split != "guard":
                    entry = records[cid][name]
                    count[entry["status"]] += 1
                    if entry["deletion"] is not None:
                        count["deletion_" + entry["deletion"]] += 1
                    if entry["preview_parts"] is not None:
                        states = entry["preview_parts"]
                        count["preview_exact"] += "exact" in states and all(s in {"exact", "no_link"} for s in states)
            totals[name][split] = count
    preserved = {"exact", "contains", "other_role"}
    for old, new in pairs:
        tally = {}
        for split, ids in (("design", ordered[:12]), ("audit", ordered[12:])):
            count = Counter()
            for cid in ids:
                before, after = records[cid][old], records[cid][new]
                if before["over"] and not after["over"]:
                    count["over_to_" + after["status"]] += 1
                    if after.get("rejected_reply_still_over") is True:
                        count["over_to_rejected_still_listing_excess"] += 1
                if (before["status"] == "exact") != (after["status"] == "exact"):
                    count["exact_gains" if after["status"] == "exact" else "exact_losses"] += 1
                for index, (role, _) in enumerate(audit[cid][1]):
                    if role in {"n", "?"}:
                        continue
                    a = before["parts"] is not None and before["parts"][index] in preserved
                    b = after["parts"] is not None and after["parts"][index] in preserved
                    if a != b:
                        count["claim_witness_gains" if b else "claim_witness_losses"] += 1
            tally[split] = count
        changes[old + "/" + new] = tally
    return {"audit_sha256": AUDIT_SHA256, "profiles": totals, "transitions": changes}
