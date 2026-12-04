"""Offline CLUE v3.3 entry points. The reader surface never accepts reviewer credentials."""

import argparse
from pathlib import Path
from . import evaluation as ev
from . import models
from .core import canonical, digest, read_json, rows, write_json
from .demo import demo
from .operations import Runtime
from .policy import fit_crt


def main(argv=None):
    p = argparse.ArgumentParser(prog="clue")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name, *fields):
        x = sub.add_parser(name)
        for f in fields:
            x.add_argument("--" + f, required=True)
        return x

    models.add_args(sub.add_parser("infer"))
    cmd("demo", "out")
    cmd("init", "out")
    cmd("calibrate", "scores", "reference", "out").add_argument(
        "--replace-repeat-crt", help="Preserve a verified legacy calibration and retire its repeat-only exclusion.",
    )
    cmd("policy-study", "rows", "config", "out")
    cmd("environment-study", "blocks", "initial", "alternative", "budget", "out")
    cmd("compare", "rows", "policies", "budget", "out")
    cmd("freeze", "record", "out")
    cmd("seal", "vault", "first", "second", "rows", "policies", "budget")

    def op(name, *fields, private=True):
        return cmd(name, "db", *(["key"] if private else []), *fields)

    configure = op("configure", "crt", "phase")
    configure.add_argument("--challengers")
    configure.add_argument("--expect-crt", help="Require this exact active predecessor before replacing it.")
    op(
        "attest",
        "first",
        "second",
        "rows",
        "policies",
        "budget",
        "vault",
        "oversight",
        "approval",
        "out",
    )
    op("authorize", "scope", "until", "cap", "audit-due", "evidence")
    op("receive", "article").add_argument("--previous")
    op("ingest", "input", "scores").add_argument("--previous")
    m = op("live", "article", "ax-dir", "nli-dir", "device")
    models.add_article_args(m)
    m.add_argument("--citation-nli-dir")
    m.add_argument("--previous")
    m.add_argument("--raw-out", required=True)
    designation = op(
        "designate", "case", "hash", "candidate", "ax-dir", "nli-dir", "device"
    )
    models.add_article_args(designation)
    designation.add_argument("--citation-nli-dir")
    op("list", private=False)
    op("show", "case", private=False)
    op("reader", "case", private=False)
    op("original", "case", private=False)
    op("appeal", "case", "reason", private=False)
    op("blind", "case")
    z = op("review", "case", "hash", "operation")
    z.add_argument("--value", default="")
    z.add_argument("--reason", default="")
    op("release-ready", "case", "hash")
    op("withdraw", "case", "reason")
    op("queue").add_argument(
        "--reprocess",
        action="store_true",
        help="List unfinished work requiring reprocessing under the current policy or scope.",
    )
    op("dashboard")
    op("logs").add_argument("--case")
    op("availability", "state")
    op("stop", "reason").add_argument(
        "--scope",
        help="Verified affected impact levels separated by commas. Omit for global stop.",
    )
    op("resume", "incident", "checks")
    op("monitor", "observations")
    op("audit-draw", "seed", "rate", "due", "out")
    op("audit-label", "case", "record")
    op("restore-reviewer", "person", "record")
    a = p.parse_args(argv)
    name = a.cmd
    if name == "infer":
        return print(models.run(a))
    if name == "demo":
        return print(canonical(demo(a.out)))
    if name == "init":
        db = Runtime.create(a.out)
        db.close()
        return print(str(Path(a.out) / "ledger.sqlite"))
    if name == "freeze":
        return ev.freeze(a.out, read_json(a.record))
    if name == "seal":
        return print(
            canonical(
                ev.sealed(
                    a.vault,
                    read_json(a.first),
                    read_json(a.second),
                    list(rows(a.rows)),
                    read_json(a.policies),
                    read_json(a.budget),
                )
            )
        )
    if name == "policy-study":
        from .experiments import compare_suite

        return write_json(a.out, compare_suite(list(rows(a.rows)), read_json(a.config)))
    if name == "environment-study":
        from .experiments import environment_replay

        return write_json(
            a.out,
            environment_replay(
                read_json(a.blocks),
                read_json(a.initial),
                read_json(a.alternative),
                read_json(a.budget),
            ),
        )
    if name == "compare":
        result = ev.choose(
            list(rows(a.rows)), read_json(a.policies), read_json(a.budget)
        )
        return write_json(a.out, result)
    if name == "calibrate":
        c, n = fit_crt(
            list(rows(a.scores)), list(rows(a.reference)),
            replace_repeat_crt=read_json(a.replace_repeat_crt) if a.replace_repeat_crt else None,
        )
        write_json(a.out, c)
        return print(canonical(n))
    ledger = Runtime(a.db)
    key = Path(a.key).read_text().strip() if hasattr(a, "key") else None
    try:
        if name == "configure":
            res = ledger.configure(
                key,
                read_json(a.crt),
                int(a.phase),
                read_json(a.challengers) if a.challengers else [],
                expected_crt=digest(read_json(a.expect_crt)) if a.expect_crt else None,
            )
        elif name == "attest":
            evidence = ledger.attest(
                key,
                read_json(a.first),
                read_json(a.second),
                list(rows(a.rows)),
                read_json(a.policies),
                read_json(a.budget),
                a.vault,
                read_json(a.oversight),
                a.approval,
            )
            write_json(a.out, evidence)
            res = {"registered": True}
        elif name == "authorize":
            res = ledger.authorize(
                key,
                [int(x) for x in a.scope.split(",")],
                float(a.until),
                int(a.cap),
                float(a.audit_due),
                read_json(a.evidence),
            )
        elif name == "receive":
            res = ledger.receive(key, read_json(a.article), a.previous)
        elif name == "ingest":
            articles = list(rows(a.input))
            scores = list(rows(a.scores))
            index = {r["case_id"]: r for r in scores}
            ids = {x["case_id"] for x in articles}
            if (
                set(index) != ids
                or len(index) != len(scores)
                or len(ids) != len(articles)
            ):
                raise ValueError("unaligned_batch")
            res = [
                {
                    "id": x["case_id"],
                    "state": ledger.ingest_cached(
                        key, x, index[x["case_id"]], a.previous
                    ),
                }
                for x in articles
            ]
        elif name == "live":
            result = ledger.live(
                key,
                read_json(a.article),
                lambda: models.configured_models(a),
                a.previous,
            )
            write_json(a.raw_out, result.pop("result"))
            res = result
        elif name == "designate":
            res = ledger.designate(
                key,
                a.case,
                a.hash,
                read_json(a.candidate),
                models.configured_models(a),
            )
        elif name in ("list", "show"):
            return print(ledger.reader_screen(getattr(a, "case", None)))
        elif name == "reader":
            res = ledger.reader(a.case)
        elif name == "original":
            res = ledger.original(a.case)
        elif name == "blind":
            res = ledger.blind(key, a.case)
        elif name == "appeal":
            res = ledger.appeal(a.case, a.reason)
        elif name == "review":
            res = ledger.review(key, a.case, a.hash, a.operation, a.value, a.reason)
        elif name == "release-ready":
            res = ledger.release_ready(key, a.case, a.hash)
        elif name == "withdraw":
            res = ledger.withdraw(key, a.case, a.reason)
        elif name == "queue":
            res = ledger.queue(key, reprocess=a.reprocess)
        elif name == "dashboard":
            res = ledger.dashboard(key)
        elif name == "logs":
            res = ledger.event_rows(key, a.case)
        elif name == "stop":
            res = ledger.stop(
                key, a.reason, [int(i) for i in a.scope.split(",")] if a.scope else None
            )
        elif name == "resume":
            res = ledger.resume(key, a.incident, read_json(a.checks))
        elif name == "monitor":
            res = ledger.monitor(key, read_json(a.observations))
        elif name == "availability":
            if a.state not in ("available", "unavailable"):
                raise ValueError("invalid_availability")
            res = ledger.availability(key, a.state == "available")
        elif name == "audit-draw":
            res = ledger.sample_audit(key, a.seed, float(a.rate), float(a.due))
            write_json(a.out, res)
            res = {"drawn": len(res)}
        elif name == "audit-label":
            res = ledger.audit_label(key, a.case, **read_json(a.record))
        elif name == "restore-reviewer":
            res = ledger.restore_reviewer(key, a.person, a.record)
        print(canonical(res))
    finally:
        ledger.close()
