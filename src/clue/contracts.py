"""Strict, fail-closed input and model-candidate contracts."""

import json
import re

AXES = ("IG", "SE", "HCI")


def valid_policy(policy):
    if not isinstance(policy, dict):
        return False
    cases = policy.get("case_ids")
    reviewers = policy.get("reviewers")
    ttl = policy.get("approval_ttl_seconds")
    return (
        type(policy.get("enabled")) is bool
        and isinstance(policy.get("config_id"), str)
        and bool(policy["config_id"])
        and isinstance(cases, list)
        and all(isinstance(x, str) and x for x in cases)
        and isinstance(reviewers, dict)
        and all(
            isinstance(k, str) and k and isinstance(v, str) and v
            for k, v in reviewers.items()
        )
        and type(ttl) is int
        and 0 < ttl <= 86400
        and policy.get("execution_mode", "natural") in ("natural", "synthetic_control")
    )


def valid_control_origins(article, candidate):
    return (
        article.get("data_origin") == "synthetic"
        and candidate.get("origin") == "synthetic_control"
    )


INPUT_FIELDS = {
    "case_id",
    "source_group_id",
    "body_version",
    "context_version",
    "title",
    "body",
    "segments",
    "display_context",
    "rights",
    "exposure",
    "source_url",
    "data_origin",
}


def result(value, errors):
    return {"ok": not errors, "value": value if not errors else None, "errors": errors}


def combine_scores(scores):
    if not isinstance(scores, dict) or set(scores) != set(AXES):
        raise ValueError("scores must contain IG/SE/HCI")
    values = list(scores.values())
    if any(
        v is not None and (type(v) is not int or v not in (0, 1, 2)) for v in values
    ):
        raise ValueError("scores must be 0/1/2/null")
    if None in values:
        return "undetermined"
    if 2 in values:
        return "clickbait"
    if 1 in values:
        return "borderline"
    return "non_clickbait"


def validate_input(payload, *, evaluation=False):
    errors = []
    if not isinstance(payload, dict):
        return result(None, ["input_not_object"])
    if set(payload) - INPUT_FIELDS:
        errors.append("unrecognized_input_fields")
    if payload.get("data_origin", "unconfirmed") not in (
        "unconfirmed",
        "synthetic",
        "permitted_dataset",
    ):
        errors.append("invalid_data_origin")
    for key in (
        "case_id",
        "source_group_id",
        "body_version",
        "context_version",
        "title",
        "body",
    ):
        if not isinstance(payload.get(key), str) or not payload[key].strip():
            errors.append("missing_" + key)
    context = payload.get("display_context", {})
    if (
        not isinstance(context, dict)
        or context.get("status") not in ("present", "absent")
        or not isinstance(context.get("text"), str)
    ):
        errors.append("context_unavailable")
    elif (context["status"] == "present" and not context["text"].strip()) or (
        context["status"] == "absent" and context["text"]
    ):
        errors.append("context_inconsistent")
    rights = payload.get("rights", {})
    if not isinstance(rights, dict) or rights.get("inference") is not True:
        errors.append("inference_not_permitted")
    exposure = payload.get("exposure", {})
    purpose = "evaluation" if evaluation else "development"
    if (
        not isinstance(exposure, dict)
        or exposure.get("purpose") != purpose
        or exposure.get("reserved") is not evaluation
    ):
        errors.append("not_reserved_evaluation" if evaluation else "not_unreserved_development")
    segments = payload.get("segments")
    body = payload.get("body", "")
    if not isinstance(segments, list) or not segments:
        errors.append("missing_segments")
    elif isinstance(body, str):
        ids = set()
        previous = 0
        for s in segments:
            if (
                not isinstance(s, dict)
                or not isinstance(s.get("id"), str)
                or not s["id"]
                or s["id"] in ids
            ):
                errors.append("invalid_segment_id")
                continue
            ids.add(s["id"])
            start, end = s.get("start"), s.get("end")
            if (
                type(start) is not int
                or type(end) is not int
                or not (previous <= start < end <= len(body))
            ):
                errors.append("invalid_segment_range")
                continue
            if body[previous:start].strip():
                errors.append("unmapped_body")
            previous = end
        if body[previous:].strip():
            errors.append("unmapped_body")
    url = payload.get("source_url")
    if url is not None and (
        not isinstance(url, str) or not url.startswith(("https://", "http://"))
    ):
        errors.append("invalid_source_url")
    return result(payload, errors)


def validate_candidate(candidate):
    errors = []
    if not isinstance(candidate, dict):
        return result(None, ["candidate_not_object"])
    for key in (
        "analysis_id",
        "config_id",
        "case_id",
        "body_version",
        "context_version",
        "title_claim",
        "reason",
        "origin",
    ):
        if not isinstance(candidate.get(key), str) or not candidate[key].strip():
            errors.append("missing_" + key)
    if (
        type(candidate.get("analysis_version")) is not int
        or candidate["analysis_version"] < 1
    ):
        errors.append("invalid_analysis_version")
    for key in ("conditions", "limitations", "reason_codes"):
        if not isinstance(candidate.get(key), list) or not all(
            isinstance(x, str) and x.strip() for x in candidate[key]
        ):
            errors.append("invalid_" + key)
    if not candidate.get("limitations"):
        errors.append("missing_limitations")
    try:
        label = combine_scores(candidate.get("scores"))
        if label != candidate.get("clickbait_label"):
            errors.append("label_mismatch")
        status = "insufficient_information" if label == "undetermined" else "assessable"
        if candidate.get("assessment_status") != status:
            errors.append("assessment_status_mismatch")
    except ValueError:
        errors.append("invalid_scores")
    citations = candidate.get("citations")
    if not isinstance(citations, list) or (
        not citations and candidate.get("clickbait_label") != "undetermined"
    ):
        errors.append("missing_citations")
    elif any(
        not isinstance(c, dict)
        or not isinstance(c.get("quote"), str)
        or not c["quote"].strip()
        or not isinstance(c.get("segment_id"), str)
        for c in citations
    ):
        errors.append("invalid_citations")
    return result(candidate, errors)


def _unique_object(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("duplicate_model_json_key")
        fields[key] = value
    return fields


def decode_model_json(raw_text):
    transforms = []
    if isinstance(raw_text, str):
        fence = re.fullmatch(
            r"\s*```(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n```\s*", raw_text
        )
        if fence:
            raw_text = fence.group(1)
            transforms.append("unwrap_json_fence")
    return json.loads(raw_text, object_pairs_hook=_unique_object), transforms


def normalize_candidate(raw_text, context):
    try:
        value, transforms = decode_model_json(raw_text)
    except (ValueError, TypeError):
        return result(None, ["parse_failure"])
    if not isinstance(value, dict):
        return result(None, ["candidate_not_object"])
    # IDs and provenance always come from the host, never from model authority.
    for key in (
        "case_id",
        "body_version",
        "context_version",
        "analysis_id",
        "analysis_version",
        "config_id",
        "origin",
    ):
        if key in context:
            value[key] = context[key]
    normalized = validate_candidate(value)
    normalized["transforms"] = transforms
    return normalized
