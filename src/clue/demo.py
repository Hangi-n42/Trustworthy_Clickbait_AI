"""Deterministic control exercise; role actions are scripted and labelled as such."""

from datetime import datetime, timezone
from pathlib import Path
from .core import digest, write_json
from .operations import Runtime
from .policy import initial_crt


def fixture(k, p=0.9, impact=1):
    title = "가상은행은 대출 금리를 인하했다."
    a = {
        "case_id": k,
        "version": "1",
        "title": title,
        "body": title + "\n적용 대상은 신규 대출이다.",
        "local_inference": True,
        "quotation": True,
    }
    scores = {
        name: {"score": v, "reason": None}
        for name, v in [
            ("dq1", p),
            ("dq1b", 0.05),
            ("dq5", 0.05 if impact == 1 else 0.95),
            ("dq6", 0.95 if impact == 3 else 0.05),
        ]
    }
    r = {
        "case_id": k,
        "article_hash": digest(a),
        "fingerprint": "synthetic-fixture",
        "scores": scores,
        "alt": {"raw": p},
        "errors": {},
        "candidate": {
            "claim": title,
            "reason": "context",
            "support": [1],
            "counter": [],
        },
        "relations": [{"entailment": 0.9, "contradiction": 0.05, "neutral": 0.05}],
    }
    return a, r


def demo(dest):
    dest = Path(dest)
    now = [datetime(2026, 12, 3, 0, tzinfo=timezone.utc).timestamp()]
    clock = lambda: now[0]
    db = Runtime.create(dest, True, clock)
    keys = {k: (dest / (k + ".key")).read_text() for k in ("tech", "lead", "primary")}
    tech, lead, primary = [keys[k] for k in ("tech", "lead", "primary")]
    crt = initial_crt()
    crt.update(
        id="demo-crt",
        fingerprint="synthetic-fixture",
        calibration={"ax": [1, 0], "alt": [1, 0]},
    )
    challenge = dict(
        crt,
        id="demo-all-review",
        thresholds={"low": [None, None, None], "high": [None, None]},
    )
    report = {
        "mode": "injected engineering exercise; controlled clock and scripted actors",
        "steps": [],
    }

    def step(name, k, expected):
        view = db.reader(k)
        actual = view["state"]
        if actual != expected:
            raise AssertionError((name, actual, expected))
        report["steps"].append(
            {
                "step": name,
                "case_id": k,
                "version": view["version"],
                "reader": actual,
                "internal": db.case(k)["state"],
                **({"correction": view["correction"]} if "correction" in view else {}),
                **(
                    {
                        "list_screen": db.reader_screen(),
                        "detail_screen": db.reader_screen(k),
                    }
                    if k == "A"
                    else {}
                ),
            }
        )

    def submit(k, p, impact=1):
        a, r = fixture(k, p, impact)
        db.submit(tech, a, r)
        return a, r

    def review(k, action):
        h = db.blind(primary, k)["hash"]
        db.review(primary, k, h, "lock", action, "시나리오 원문 확인")
        db.review(primary, k, h, "reveal")
        return db.review(primary, k, h, "decide", action, "시나리오 근거 확인")

    db.configure(lead, crt, 0, [challenge])
    submit("SHADOW", 0.9)
    step("phase0", "SHADOW", "none")
    db.configure(lead, crt, 1, [challenge])
    a, r = submit("A", 0.93, 3)
    step("before review", "A", "none")
    review("A", "preview")
    step("risk 3 preapproval", "A", "preview")
    old = db.case("A")["hash"]
    now[0] += 1
    revised = dict(
        a,
        version="2",
        body="가상은행은 대출 금리를 인하하지 않았다.\n기존 금리를 유지한다.",
    )
    intake = db.receive(tech, revised, old)
    step("source correction received", "A", "none")
    assert db.reader("A")["correction"]["previous_version"] == a["version"]
    checked = dict(
        r,
        article_hash=digest(revised),
        candidate=dict(r["candidate"], support=[], counter=[1]),
        relations=[{"entailment": 0.02, "neutral": 0.03, "contradiction": 0.95}],
    )
    db.submit(tech, revised, checked, intake)
    step("revision checked before new approval", "A", "none")
    now[0] += 1
    review("A", "preview")
    step("corrected source reapproved", "A", "preview")
    assert (
        db.reader("A")["preview"]["quotes"][0]["text"]
        == revised["body"].splitlines()[0]
    )
    a, r = fixture("B", 0.9)
    a["body"] = ""
    r["article_hash"] = digest(a)
    db.submit(tech, a, r)
    step("missing body", "B", "unavailable")
    a, r = fixture("C", 0.8, 2)
    r["relations"] = [{"entailment": 0.1, "neutral": 0.8, "contradiction": 0.1}]
    db.submit(tech, a, r)
    step("failed quote", "C", "none")
    before = db.blind(primary, "C")["hash"]
    db.review(primary, "C", before, "lock", "preview", "원문 근거 지정 필요")
    db.review(primary, "C", before, "reveal")
    candidate = {"claim": a["title"], "reason": "scope", "support": [1], "counter": []}

    class InjectedCheck:
        fingerprint = "synthetic-fixture"

        def check(self, article, c):
            return [{"entailment": 0.93, "neutral": 0.05, "contradiction": 0.02}]

    db.designate(primary, "C", before, candidate, InjectedCheck())
    review("C", "preview")
    step("corrected and reapproved", "C", "preview")
    db.configure(lead, crt, 2, [challenge])
    w = {"mode": "injected", "crt": digest(crt), "scopes": [1, 2, 3]}
    db.authorize(lead, [1, 2, 3], now[0] + 200, 4, now[0] + 150, w)
    submit("AUTO-P", 0.96)
    step("private injected preview", "AUTO-P", "preview")
    submit("AUTO-N", 0.04)
    step("private injected no indicator", "AUTO-N", "none")
    db.appeal("AUTO-P", "시나리오의 근거 오류 확인 요청")
    now[0] += 1
    incident = db.monitor(tech, {"severe_confirmed": True, "source": "injected"})
    step("stop and withdraw", "AUTO-P", "withdrawn")
    submit("AFTER", 0.04)
    step("post-stop pending", "AFTER", "none")
    try:
        db.resume(tech, incident, {})
    except PermissionError:
        pass
    else:
        raise AssertionError("technical_restart_allowed")
    affected = db.dashboard(primary)["incidents"][-1]["affected"]
    if not {"AUTO-N", "AUTO-P"}.issubset(affected):
        raise AssertionError("incomplete retrospective search")
    db.resume(
        lead,
        incident,
        {
            "cause": "주입 오류",
            "retest": "scenario-check",
            "reader_check": "withdrawal checked",
            "remaining": "새 자동화 승인 없음",
        },
    )
    report["incident"] = {
        "id": incident,
        "affected": affected,
        "after_phase": db.get("phase"),
        "new_grant": db.get("grant"),
    }
    report["trace"] = [
        {
            k: v
            for k, v in x.items()
            if k in ("n", "ts", "actor", "case_id", "kind", "data")
        }
        for x in db.event_rows(lead)
    ]
    report["dashboard"] = db.dashboard(primary)
    write_json(dest / "demo.json", report)
    db.close()
    return {
        "report": str(dest / "demo.json"),
        "steps": len(report["steps"]),
        "incident": incident,
    }
