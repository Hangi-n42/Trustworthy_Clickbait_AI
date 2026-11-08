import hmac
import time

from .checks import check_evidence
from .context import context_check_errors
from .contracts import valid_policy
from .provenance import verify_provenance
from .records import digest
from .review import CONTEXT_KEYS, sign


def decide_publication(
    article, candidate, review, policy, *, secret, context_check=None, now=None
):
    if not valid_policy(policy):
        return {"status": "held", "reasons": ["invalid_policy"]}
    now = time.time() if now is None else now
    errors = check_evidence(article, candidate)["errors"]
    mode = policy.get("execution_mode", "natural")
    if mode == "natural":
        if not verify_provenance(article, candidate, secret):
            errors.append("unverified_provenance")
        errors.extend(context_check_errors(article, candidate, context_check, secret))
    if mode == "synthetic_control" and candidate.get("origin") != "synthetic_control":
        errors.append("invalid_control_origin")
    if policy.get("enabled") is not True:
        errors.append("disabled")
    if article.get("case_id") not in policy.get("case_ids", []):
        errors.append("unsupported_case")
    if candidate.get("config_id") != policy.get("config_id"):
        errors.append("unsupported_config")
    if candidate.get("clickbait_label") == "borderline":
        errors.append("unresolved_borderline")
    try:
        if not isinstance(review, dict):
            raise ValueError("missing_review")
        record = {k: v for k, v in review.items() if k != "signature"}
        if not hmac.compare_digest(sign(record, secret), review.get("signature", "")):
            raise ValueError("invalid_signature")
        if record["decision"] != "approve":
            raise ValueError("not_approved")
        if (
            record["article_hash"] != digest(article)
            or record["candidate_hash"] != digest(candidate)
            or record["policy_hash"] != digest(policy)
        ):
            raise ValueError("stale_review")
        if mode == "natural" and record.get("context_check_hash") != digest(context_check):
            raise ValueError("stale_context_check")
        if policy.get("reviewers", {}).get(record["account"]) != record["reviewer"]:
            raise ValueError("unauthorized_review")
        if set(record["context"]) != CONTEXT_KEYS or any(
            v is not True for v in record["context"].values()
        ):
            raise ValueError("context_unconfirmed")
        ttl = policy.get("approval_ttl_seconds")
        if (
            type(ttl) is not int
            or not 0 < ttl <= 86400
            or not 0 <= now - record["timestamp"] <= ttl
        ):
            raise ValueError("expired_review")
    except (ValueError, KeyError, TypeError) as exc:
        errors.append(str(exc))
    if errors:
        return {
            "status": "held",
            "reasons": errors,
            "source_url": article.get("source_url"),
        }
    fields = (
        "analysis_id",
        "analysis_version",
        "config_id",
        "case_id",
        "body_version",
        "context_version",
        "clickbait_label",
        "title_claim",
        "reason",
        "citations",
        "conditions",
        "limitations",
        "origin",
    )
    return {
        "status": "provided",
        "execution_mode": mode,
        "input_origin": article.get("data_origin", "unconfirmed"),
        "bundle": {k: candidate[k] for k in fields},
        "source_url": article.get("source_url"),
        "notice": "제목·본문 비교 결과이며 기사 사실성·투자 안전성을 보증하지 않습니다.",
    }
