"""Host-signed output and revision lineage within the local trust boundary."""

import copy
import hashlib
import hmac

from .records import digest


def signature(record, secret):
    if not isinstance(secret, str) or len(secret) < 32:
        raise ValueError("host key required")
    return hmac.new(
        secret.encode(), digest(record).encode(), hashlib.sha256
    ).hexdigest()


def seal_candidate(article, candidate, secret, *, raw_hash=None, parent=None):
    value = copy.deepcopy(candidate)
    value.pop("_provenance", None)
    record = {
        "article_hash": digest(article),
        "candidate_hash": digest(value),
        "analysis_id": value["analysis_id"],
        "analysis_version": value["analysis_version"],
        "origin": value["origin"],
        "raw_hash": raw_hash,
        "parent": parent,
    }
    value["_provenance"] = {**record, "signature": signature(record, secret)}
    return value


def verify_provenance(article, candidate, secret):
    try:
        receipt = candidate["_provenance"]
        if not isinstance(receipt, dict):
            return False
        record = {k: v for k, v in receipt.items() if k != "signature"}
        value = {k: v for k, v in candidate.items() if k != "_provenance"}
        if not hmac.compare_digest(signature(record, secret), receipt["signature"]):
            return False
        if record["article_hash"] != digest(article) or record[
            "candidate_hash"
        ] != digest(value):
            return False
        if (
            record["analysis_id"] != value["analysis_id"]
            or record["analysis_version"] != value["analysis_version"]
            or record["origin"] != value["origin"]
        ):
            return False
        if record["origin"] == "natural_ax_output":
            return (
                record["analysis_version"] == 1
                and isinstance(record["raw_hash"], str)
                and len(record["raw_hash"]) == 64
                and record["parent"] is None
            )
        if record["origin"] == "human_revision":
            parent = record["parent"]
            if not isinstance(parent, dict):
                return False
            parent_record = {k: v for k, v in parent.items() if k != "signature"}
            return (
                hmac.compare_digest(
                    signature(parent_record, secret), parent["signature"]
                )
                and parent["article_hash"] == record["article_hash"]
                and parent["analysis_id"] == record["analysis_id"]
                and record["analysis_version"] == parent["analysis_version"] + 1
            )
    except (KeyError, TypeError, ValueError):
        pass
    return False


def revise_candidate(article, original, edits, secret):
    if not verify_provenance(article, original, secret):
        raise ValueError("parent provenance invalid")
    allowed = {
        "scores",
        "assessment_status",
        "clickbait_label",
        "title_claim",
        "reason_codes",
        "reason",
        "citations",
        "conditions",
        "limitations",
    }
    if not isinstance(edits, dict) or not edits or set(edits) - allowed:
        raise ValueError("invalid editable fields")
    value = copy.deepcopy(original)
    value.update(edits)
    value["analysis_version"] += 1
    value["origin"] = "human_revision"
    return seal_candidate(article, value, secret, parent=original["_provenance"])
