from .contracts import validate_candidate, validate_input
from .records import digest


def check_evidence(article, candidate, *, evaluation=False):
    errors = validate_input(article, evaluation=evaluation)["errors"]
    errors += validate_candidate(candidate)["errors"]
    if errors:
        return {"ok": False, "errors": errors}
    for key in ("case_id", "body_version", "context_version"):
        if article[key] != candidate[key]:
            errors.append(key + "_mismatch")
    if article["rights"].get("quotation") is not True:
        errors.append("quotation_not_permitted")
    if candidate["clickbait_label"] == "undetermined":
        errors.append("undetermined")
    if candidate["clickbait_label"] in ("clickbait", "borderline") and not candidate["reason_codes"]:
        errors.append("missing_reason_codes")
    segments = {
        s["id"]: article["body"][s["start"] : s["end"]] for s in article["segments"]
    }
    for c in candidate["citations"]:
        if (
            c["segment_id"] not in segments
            or c["quote"] not in segments[c["segment_id"]]
        ):
            errors.append("citation_not_at_location")
    return {
        "ok": not errors,
        "errors": errors,
        "article_hash": digest(article),
        "candidate_hash": digest(candidate),
        "context_review": "required",
    }
