"""Review, audit and recovery operations built on the same publication ledger."""

from collections import Counter, defaultdict
import math
from .core import digest, strict_json, validate_article
from .policy import route, signals
from .store import Ledger


class Runtime(Ledger):
    def attest(
        self, key, first, second, data, policies, budget, vault, oversight, approval
    ):
        """Recompute evidence from frozen inputs inside an authorized local session."""
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from .evaluation import sealed, verify_release
        from .core import read_json

        with self.action(key, {"lead"}, "attest_sealed") as who:
            crt = self.get("crt")
            if (
                self.get("phase") != 2
                or self.get("stopped")
                or not approval.strip()
                or self.get("simulated")
            ):
                raise ValueError("invalid_attestation_context")
            proposed = next(
                (p for p in policies if p["id"] == second["record"]["candidate"]), None
            )
            if (
                not proposed
                or proposed["thresholds"] != crt["thresholds"]
                or second["record"]["crt"] != digest(crt)
            ):
                raise ValueError("different_candidate_crt")
            keyname = digest(sorted(r["group"] for r in data))
            if not (Path(vault) / (keyname + ".consumed")).is_file():
                raise ValueError("sealed_run_missing")
            registered = read_json(Path(vault) / (keyname + ".result.json"))
            with TemporaryDirectory() as tmp:
                replay = sealed(tmp, first, second, data, policies, budget)
            if digest(replay) != registered["sha256"] or replay != registered["record"]:
                raise ValueError("sealed_replay_mismatch")
            w = {"sealed": replay, "oversight": oversight, "signed_record": approval}
            if not verify_release(w, crt, False, replay["scopes"]):
                raise ValueError("independent_release_conditions_unmet")
            self.log(
                who["name"],
                "",
                "verified_release",
                evidence=digest(w),
                epoch=self.get("epoch"),
                record=approval,
            )
            return w

    def should_skip(self, r):
        self.db.execute("BEGIN")
        try:
            c = self.get("crt")
            s = signals(r, c)
            return (
                self.get("phase") == 2
                and self.grant_ok(s["impact"])
                and not self.blocked()
                and route(s, c["thresholds"]) == "none"
            )
        finally:
            self.db.commit()

    def live(self, key, a, models, previous=None):
        validate_article(a)
        with self.action(key, {"technical"}, "run", a["case_id"]):
            pass
        result = models.process(a, self.should_skip)
        state = self.submit(key, a, result, previous)
        return {
            "state": state,
            "case_id": a["case_id"],
            "hash": self.case(a["case_id"])["hash"],
            "result": result,
        }

    def designate(self, key, k, expected, candidate, models):
        with self.action(key, {"primary", "lead"}, "start_designation", k):
            d = self.case(k)
            if (
                d["hash"] != expected
                or models.fingerprint != d["result"]["fingerprint"]
            ):
                raise ValueError("stale_designation_or_different_model")
        rel = models.check(d["article"], candidate)
        from .core import title_parts

        part_rel = (
            models.clauses(d["article"], candidate)
            if len(title_parts(d["article"]["title"])) > 1
            else []
        )
        result = dict(
            d["result"], candidate=candidate, relations=rel, part_relations=part_rel
        )
        return self.submit(key, d["article"], result, expected, designated=True)

    def release_ready(self, key, k, expected):
        with self.action(key, {"primary", "lead"}, "release_ready", k) as who:
            d = self.case(k)
            if d["state"] != "ready" or d["hash"] != expected:
                raise ValueError("fresh_approval_required")
            ev = self.db.execute(
                "SELECT data FROM events WHERE case_id=? AND kind='approved_held' ORDER BY n DESC LIMIT 1",
                (k,),
            ).fetchone()
            if ev is None:
                raise ValueError("approval_missing")
            approved = strict_json(ev[0])
            if approved["hash"] != expected:
                raise ValueError("approval_mismatch")
            self.publish(d, who["name"], approved["action"])
            return self.case(k)["state"]

    def withdraw(self, key, k, reason):
        with self.action(key, {"lead", "primary", "technical"}, "withdraw", k) as who:
            d = self.case(k)
            if not reason.strip():
                raise ValueError("reason_required")
            self.db.execute("UPDATE cases SET state='withdrawn' WHERE id=?", (k,))
            self.log(who["name"], k, "withdrawn", reason=reason, hash=d["hash"])

    def dashboard(self, key):
        with self.action(key, {"lead", "primary", "technical"}, "dashboard"):
            cases = list(self.db.execute("SELECT state,sig,target FROM cases"))
            return {
                "realtime": {
                    "phase": self.get("phase"),
                    "stopped": self.get("stopped"),
                    "epoch": self.get("epoch"),
                    "crt": self.get("crt")["id"],
                    "grant": self.get("grant"),
                    "available": self.get("available"),
                    "states": dict(Counter(r["state"] for r in cases)),
                    "risk_flags": dict(
                        Counter(
                            f for r in cases for f in strict_json(r["sig"])["flags"]
                        )
                    ),
                },
                "delayed": self.audit_metrics(),
                "incidents": [
                    dict(r, affected=strict_json(r["affected"]))
                    for r in self.db.execute("SELECT * FROM incidents")
                ],
            }

    def sample_audit(self, key, seed, rate, due):
        with self.action(key, {"lead", "primary"}, "audit_sample") as who:
            if not 0 < rate <= 1 or due <= self.clock() or not str(seed).strip():
                raise ValueError("invalid_audit_plan")
            groups = defaultdict(list)
            for row in self.db.execute("SELECT id,hash,state,sig FROM cases"):
                groups[(row["state"], strict_json(row["sig"])["impact"])].append(
                    dict(row)
                )
            packet = []
            for stratum, items in groups.items():
                size = math.ceil(rate * len(items))
                # Seed is a precommitted randomization input; rank sampling without replacement.
                chosen = sorted(items, key=lambda r: digest([seed, r["hash"]]))[:size]
                pi = size / len(items)
                for r in chosen:
                    dup = self.db.execute(
                        "SELECT 1 FROM events WHERE case_id=? AND kind='audit_draw' AND json_extract(data,'$.hash')=?",
                        (r["id"], r["hash"]),
                    ).fetchone()
                    if dup:
                        raise ValueError("audit_draw_already_fixed")
                    self.log(
                        who["name"],
                        r["id"],
                        "audit_draw",
                        hash=r["hash"],
                        stratum=stratum,
                        pi=pi,
                        due=due,
                        seed=digest(seed),
                    )
                    d = self.case(r["id"])
                    packet.append(
                        {
                            "article": d["article"],
                            "audit_id": digest(["audit", r["hash"]]),
                        }
                    )
            return packet

    def audit_label(self, key, k, y, istar, exposed, injected, valid, reason):
        with self.action(key, {"lead", "primary"}, "audit_label", k) as who:
            if (
                type(y) != int
                or y not in (0, 1)
                or type(istar) != int
                or istar not in (1, 2, 3)
                or not all(type(v) == bool for v in (exposed, injected, valid))
                or not reason.strip()
            ):
                raise ValueError("audit_schema")
            d = self.case(k)
            raw = self.db.execute(
                "SELECT data FROM events WHERE case_id=? AND kind='audit_draw' AND json_extract(data,'$.hash')=?",
                (k, d["hash"]),
            ).fetchone()
            if not raw:
                raise ValueError("frozen_draw_required")
            if self.db.execute(
                "SELECT 1 FROM events WHERE case_id=? AND kind='audit_label' AND json_extract(data,'$.hash')=?",
                (k, d["hash"]),
            ).fetchone():
                raise ValueError("immutable_audit_reference")
            participated = bool(
                self.db.execute(
                    "SELECT 1 FROM reviews WHERE id=? AND hash=? AND person=?",
                    (k, d["hash"], who["person"]),
                ).fetchone()
            )
            read_before = bool(
                self.db.execute(
                    "SELECT 1 FROM events WHERE case_id=? AND kind='prior_log_access' AND json_extract(data,'$.hash')=? AND json_extract(data,'$.person')=?",
                    (k, d["hash"], who["person"]),
                ).fetchone()
            )
            self.log(
                who["name"],
                k,
                "audit_label",
                hash=d["hash"],
                y=y,
                istar=istar,
                valid=valid,
                eligible=not (exposed or injected or participated or read_before),
                reason=reason,
            )

    def audit_metrics(self):
        result = {"draws": 0, "eligible": 0, "missing": 0, "late": 0, "excluded": 0}
        estimates = Counter()
        for r in self.db.execute(
            "SELECT case_id,data FROM events WHERE kind='audit_draw'"
        ):
            k = r["case_id"]
            draw = strict_json(r["data"])
            label = self.db.execute(
                "SELECT ts,data FROM events WHERE kind='audit_label' AND case_id=? AND json_extract(data,'$.hash')=?",
                (k, draw["hash"]),
            ).fetchone()
            result["draws"] += 1
            if not label:
                result["missing"] += 1
                continue
            z = strict_json(label["data"])
            if not z["eligible"]:
                result["excluded"] += 1
                continue
            result["late"] += int(label["ts"] > draw["due"])
            result["eligible"] += 1
            commits = [
                (v["ts"], strict_json(v["data"]))
                for v in self.db.execute(
                    "SELECT ts,data FROM events WHERE kind='commit' AND case_id=? AND json_extract(data,'$.hash')=? AND ts<=? ORDER BY n",
                    (k, draw["hash"], draw["due"]),
                )
            ]
            ever = any(v["action"] == "preview" for _, v in commits)
            auto_none = any(
                v["action"] == "none" and v["automatic"] for _, v in commits
            )
            auto_prev = any(
                v["action"] == "preview" and v["automatic"] for _, v in commits
            )
            w = 1 / draw["pi"]
            high = z["y"] == 1 and z["istar"] >= 2
            for name, val in {
                "auto_preview": auto_prev,
                "auto_preview_normal": auto_prev and z["y"] == 0,
                "auto_none": auto_none,
                "auto_none_p1": auto_none and z["y"] == 1,
                "high_p1": high,
                "missed_auto_high": high and auto_none and not z["valid"],
                "fp_ever": ever and not z["y"],
            }.items():
                if val:
                    estimates[name] += w
            if z["istar"] == 3 and (ever or self.case(k)["target"] == "preview"):
                estimates["i3_candidates"] += w
                if auto_prev:
                    estimates["i3_missing_preapproval"] += w
        result["weighted_counts"] = dict(estimates)
        for metric, n, d in [
            ("kpi12", "auto_preview_normal", "auto_preview"),
            ("kpi13", "auto_none_p1", "auto_none"),
            ("high_auto_miss", "missed_auto_high", "high_p1"),
            ("i3_approval_missing", "i3_missing_preapproval", "i3_candidates"),
        ]:
            result[metric] = estimates[n] / estimates[d] if estimates[d] else None
        return result

    def monitor(self, key, observations):
        with self.action(key, {"lead", "primary", "technical"}, "monitor") as who:
            reason = None
            if observations.get("severe_confirmed"):
                reason = "TRG-07"
            elif observations.get("global_model_down"):
                reason = "TRG-16"
            elif observations.get("seed_approval_error"):
                person = observations.get("reviewer")
                if person not in ("mingeon", "hyeongi"):
                    raise ValueError("reviewer_required")
                self.set("suspended", sorted(set([*self.get("suspended"), person])))
                reason = "TRG-13"
            elif (
                observations.get("audit_n", 0) >= 30
                and observations.get("conflict_rate", 0) > 0.1
            ):
                reason = "TRG-14"
            elif (
                observations.get("audit_n", 0) >= 50
                and observations.get("ece", 0) > 0.1
                or observations.get("paired_deterioration")
            ):
                reason = "TRG-15"
            elif observations.get("repeat_error"):
                reason = "TRG-09"
            elif observations.get("audit_overdue"):
                reason = "TRG-08"
            grant = self.get("grant")
            if (
                not reason
                and grant
                and (
                    self.clock() >= min(grant["until"], grant["audit_due"])
                    or grant["remaining"] <= 0
                )
            ):
                reason = "TRG-17"
            self.log(
                who["name"], "", "monitor", observations=observations, trigger=reason
            )
            if reason:
                return self.stop_inside(who["name"], reason)

    def restore_reviewer(self, key, person, record):
        with self.action(key, {"lead"}, "restore_reviewer") as who:
            if not record.strip() or person not in self.get("suspended"):
                raise ValueError("retest_required")
            self.set("suspended", [x for x in self.get("suspended") if x != person])
            self.log(who["name"], "", "reviewer_restored", person=person, record=record)
