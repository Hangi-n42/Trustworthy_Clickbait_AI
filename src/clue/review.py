"""Signed decisions within a trusted local operator/OS-account boundary."""

import hashlib
import hmac
import time

from .checks import check_evidence
from .context import context_check_errors
from .contracts import valid_policy
from .provenance import verify_provenance
from .records import digest

CONTEXT_KEYS = {"subject", "scope", "negation", "conditions", "certainty"}


def sign(record, secret):
    if not isinstance(secret, str) or len(secret) < 32:
        raise ValueError("review key must contain at least 32 characters")
    return hmac.new(
        secret.encode(), digest(record).encode(), hashlib.sha256
    ).hexdigest()


def make_review(
    article, candidate, policy, *, account, secret, decision, reason, context,
    context_check=None, now=None
):
    if not valid_policy(policy):
        raise ValueError("invalid policy")
    natural = policy.get("execution_mode", "natural") == "natural"
    if natural and not verify_provenance(article, candidate, secret):
        raise ValueError("unverified inference or revision provenance")
    if (
        policy.get("execution_mode") == "synthetic_control"
        and candidate.get("origin") != "synthetic_control"
    ):
        raise ValueError("synthetic controls require explicit origin")
    reviewer = policy.get("reviewers", {}).get(account)
    if not reviewer:
        raise ValueError("unauthorized OS account")
    if (
        decision not in ("approve", "hold")
        or not isinstance(reason, str)
        or not reason.strip()
    ):
        raise ValueError("decision and reason required")
    if set(context) != CONTEXT_KEYS or any(
        type(x) is not bool for x in context.values()
    ):
        raise ValueError("all context checks required")
    if decision == "approve" and (
        not check_evidence(article, candidate)["ok"]
        or not all(context.values())
        or candidate.get("clickbait_label") == "borderline"
        or (natural and context_check_errors(article, candidate, context_check, secret))
    ):
        raise ValueError("unresolved evidence/context cannot be approved")
    record = {
        "article_hash": digest(article),
        "candidate_hash": digest(candidate),
        "policy_hash": digest(policy),
        "account": account,
        "reviewer": reviewer,
        "decision": decision,
        "reason": reason,
        "context": dict(context),
        "timestamp": time.time() if now is None else now,
    }
    if natural:
        record["context_check_hash"] = digest(context_check)
    return {**record, "signature": sign(record, secret)}
