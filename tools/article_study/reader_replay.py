"""Replay release score files in a local Phase 1 ledger. Scripted roles are a simulation."""

import argparse
import tempfile
from pathlib import Path

from clue.citation import V7_1_R9
from clue.core import canonical, digest, read_json, rows
from clue.operations import Runtime
from clue.policy import initial_crt

p = argparse.ArgumentParser(description=__doc__)
for flag in (
    "controls",
    "scores",
    "revision",
    "revision-scores",
    "restricted",
    "restricted-scores",
    "calibration",
):
    p.add_argument("--" + flag, required=True)
p.add_argument(
    "--model-dirs",
    nargs=4,
    metavar=("AX", "NLI", "CITATION", "ARTICLE"),
    help="Recheck a held synthetic correction with the production models on CUDA.",
)
args = p.parse_args()
articles = {a["case_id"]: a for a in rows(args.controls)}
scores = {a["case_id"]: a for a in rows(args.scores)}
revised = next(iter(rows(args.revision)))
new_result = next(iter(rows(args.revision_scores)))
restricted = {a["case_id"]: a for a in rows(args.restricted)}
private_results = list(rows(args.restricted_scores))
fingerprint = scores["LAB-loan"]["fingerprint"]
cal = read_json(args.calibration)
report = {}


def review(article, result, previous=None, permitted=True):
    case = article["case_id"]
    assert result["fingerprint"] == fingerprint and result["article_hash"] == digest(
        article
    )
    rt.submit(tech, article, result, previous)
    assert rt.reader(case)["state"] != "preview"
    stamp = rt.blind(primary, case)["hash"]
    for key in (primary, lead):
        rt.review(key, case, stamp, "lock", "preview", "합성 감독 시험 원문 먼저 확인")
        seen = rt.review(key, case, stamp, "reveal")
        assert seen["evidence_review"]["article_version"] == article["version"]
        assert seen["evidence_review"]["verified_links"] == (
            seen.get("preview") or {}
        ).get("coverage", [])
        assert all(
            article["title"][p["start"] : p["end"]] == p["claim"]
            for p in seen["evidence_review"]["title_parts"]
        )
        assert "evidence_review" not in rt.reader(case)
        try:
            decision = rt.review(
                key, case, stamp, "decide", "preview", "승인과 근거 및 권리 재확인"
            )
        except ValueError as exc:
            if permitted or str(exc) != "evidence_or_rights_missing":
                raise
            rt.review(
                key,
                case,
                stamp,
                "decide",
                "hold",
                "검증 가능한 근거 또는 인용 허용 범위 미충족",
            )
            break
        if decision != "second":
            break
    view = rt.reader(case)
    assert (view["state"] == "preview") == permitted
    return stamp, {
        "before_approval": "hidden",
        "reader_state": view["state"],
        "claim_count": len((view.get("preview") or {}).get("coverage", [])),
        "binding": stamp,
    }


with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp) / "simulated"
    rt = Runtime.create(db, True, lambda: 1000.0)
    tech, primary, lead = [
        (db / (role + ".key")).read_text() for role in ("tech", "primary", "lead")
    ]
    rt.configure(
        lead,
        dict(
            initial_crt(),
            id="article-p1-replay",
            fingerprint=fingerprint,
            calibration=cal,
        ),
        1,
    )
    old, report["approved"] = review(articles["LAB-loan"], scores["LAB-loan"])
    report["first_reader_screen"] = rt.reader_screen("LAB-loan")
    rt.withdraw(lead, "LAB-loan", "수정 기사 버전으로 교체")
    assert rt.reader("LAB-loan")["state"] == "withdrawn"
    rt.submit(tech, revised, new_result, old)
    try:
        rt.review(
            primary, "LAB-loan", old, "decide", "preview", "수정 전 승인 재사용 시험"
        )
    except ValueError as exc:
        assert str(exc) == "stale_or_shadow"
        report["old_approval_refused"] = str(exc)
    else:
        raise AssertionError("old approval accepted")
    if not new_result.get("preview"):
        if not args.model_dirs:
            raise ValueError("new_revision_requires_designated_gpu_recheck")
        from clue.models import LocalModels

        ax, nli, citation, article_dir = args.model_dirs
        models = LocalModels(ax, nli, "cuda", citation, article_dir, citation_version=V7_1_R9)
        failed = rt.blind(primary, revised["case_id"])["hash"]
        rt.review(
            primary, revised["case_id"], failed, "lock", "hold", "합성 정정 원문 확인"
        )
        before = rt.review(primary, revised["case_id"], failed, "reveal")
        rt.review(
            primary,
            revised["case_id"],
            failed,
            "decide",
            "hold",
            "자동 후보의 인용 역할 미검증",
        )
        if (
            revised["title"] != "은행은 대출 금리를 인하했다"
            or revised["body"]
            != "은행은 대출 금리를 인하하지 않았다.\n금리는 종전 수준을 유지한다."
        ):
            raise ValueError("synthetic_reference_does_not_match")
        candidate = dict(
            claim=revised["title"], reason="context", support=[], counter=[1]
        )
        rt.designate(primary, revised["case_id"], failed, candidate, models)
        item = rt.case(revised["case_id"])
        if item["hash"] == failed or not item["preview"]:
            raise ValueError("designated_correction_held")
        new_result = item["result"]
        report["reviewer_reselection"] = dict(
            original=failed,
            rechecked=item["hash"],
            original_failure=before["evidence_review"]["failure"],
            new_verified_links=item["preview"]["coverage"],
        )
    _, report["corrected"] = review(revised, new_result)
    report["corrected_screen"] = rt.reader_screen("LAB-loan")
    _, report["missing_evidence"] = review(
        articles["LAB-unsupported"], scores["LAB-unsupported"], permitted=False
    )
    # Verify an actual rights failure even if a technically valid candidate exists.
    private = next(
        r
        for r in private_results
        if r.get("preview") and not restricted[r["case_id"]]["quotation"]
    )
    _, report["quotation_restricted"] = review(
        restricted[private["case_id"]], private, permitted=False
    )
    report["simulated"] = True
    report["external_authorization"] = rt.get("grant") is not None
    rt.close()
print(canonical(report))
