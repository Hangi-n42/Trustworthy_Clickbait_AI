"""Review, audit and recovery operations built on the same publication ledger."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import math
from .core import canonical, digest, strict_json, validate_article
from .policy import route, signals
from .store import Ledger, VERSION_CONFLICT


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

    def reader_screen(self, case=None):
        from .core import NOTICE

        ids = (
            [case]
            if case is not None
            else [
                r[0] for r in self.db.execute("SELECT id FROM cases ORDER BY queued,id")
            ]
        )
        lines = []
        for k in ids:
            view = self.reader(k)
            lines.append(f"[{k}] {view['title']}")
            if view["state"] == "preview":
                if case is None:
                    lines.append("  본문 근거 펼치기")
                else:
                    lines.append("  " + view["preview"]["reason"])
                    quotes = {q["id"]: q for q in view["preview"]["quotes"]}
                    displayed = set()
                    for part in view["preview"].get("coverage", []):
                        for role, label in (("support", "지지"), ("counter", "반박")):
                            if part[role]:
                                positions = ", ".join(map(str, part[role]))
                                label = (
                                    "공동 지지"
                                    if part.get("jointly_required")
                                    else label
                                )
                                lines.append(
                                    f"  {part['claim']} · {label} 근거 문장 {positions}"
                                )
                                for answer in part.get("answers", []):
                                    sources = [answer, *answer.get("corroboration", [])]
                                    refs = ", ".join(str(s["sentence"]) for s in sources)
                                    lines.append(f"    {answer['metric']} {answer['value']} (원문 {refs}번)")
                                for span in part.get("witnesses", []):
                                    lines.append(
                                        f"    {span['text']} → 원문 {span['sentence']}번"
                                    )
                                for n in part[role]:
                                    quote = quotes[n]
                                    kind = (
                                        "주체 확인 문맥"
                                        if quote["kind"] == "context"
                                        else "원문"
                                    )
                                    lines.append(
                                        f"    {kind} {n}번째 문장  {quote['text']}"
                                    )
                                    displayed.add(n)
                    for q in quotes.values():
                        if q["id"] in displayed:
                            continue
                        relation = {
                            "support": "뒷받침하는 본문",
                            "counter": "다르게 서술한 본문",
                            "context": "주체 확인 문맥",
                        }[q["kind"]]
                        lines.append(f"  {relation} · {q['id']}번째 문장  {q['text']}")
            elif view["state"] == "unavailable":
                lines.append("  분석 제공 불가 · " + view["reason"])
            elif view["state"] == "withdrawn":
                lines.append(f"  분석 철회 · {view['reason']}")
                if view["time"] is not None:
                    when = datetime.fromtimestamp(view["time"], timezone.utc)
                    lines[-1] += f" ({when:%Y-%m-%d %H:%M:%S} UTC)"
            if correction := view.get("correction"):
                when = datetime.fromtimestamp(correction["time"], timezone.utc)
                lines.append(f"  {correction['reason']} ({when:%Y-%m-%d %H:%M:%S} UTC)")
            if case is not None:
                lines.append(f"  원문 조회: clue original --db <DB> --case {k}")
        lines.extend(
            [
                "",
                NOTICE,
                "이의제기: clue appeal --db <DB> --case <기사 ID> --reason <사유>",
            ]
        )
        return "\n".join(lines)

    def should_skip(self, r):
        self.db.execute("BEGIN")
        try:
            c = self.get("crt")
            s = signals(r, c)
            return (
                self.get("phase") == 2
                and self.grant_ok(s["impact"], "none")
                and not self.blocked()
                and route(s, c["thresholds"]) == "none"
            )
        finally:
            self.db.commit()

    def receive(self, key, a, previous=None):
        """Make a new source version authoritative before slow or failed inference."""
        return self._receive(key, a, previous)[0]

    def _receive(self, key, a, previous):
        problem = None
        try:
            validate_article(a)
            if not a["body"].strip():
                problem = "empty_body"
        except ValueError as error:
            if not isinstance(a, dict) or not all(
                isinstance(a.get(field), str) and a[field].strip()
                for field in ("case_id", "version")
            ):
                raise
            problem = str(error)
        k, version = a["case_id"], a["version"]
        article_hash = None if problem else digest(a)
        with self.action(key, {"technical"}, "receive", k) as who:
            old = self.db.execute("SELECT * FROM cases WHERE id=?", (k,)).fetchone()
            known = self.source_version(k, version)
            if problem and not old and problem != "empty_body":
                raise ValueError(problem)
            current = old and old["version"] == version
            if current and known:
                if known["quarantined"]:
                    return None, None
                if known["hash"] is not None and old["state"] == "unavailable":
                    saved = strict_json(old["article"])
                    if not saved["body"].strip() and known["hash"] == digest(saved):
                        self.db.execute(
                            "UPDATE versions SET hash=NULL WHERE id=? AND version=?",
                            (k, version),
                        )
                        known = self.source_version(k, version)
                if problem:
                    if known["hash"] is None:
                        return old["hash"], problem
                    # An incomplete repeat cannot supersede a completed copy of that version.
                    raise ValueError("stale_source_update")
            if current and known and known["hash"] is not None:
                if known["hash"] != article_hash:
                    self.db.execute(
                        "UPDATE versions SET quarantined=1 WHERE id=? AND version=?",
                        (k, a["version"]),
                    )
                    self.db.execute(
                        "UPDATE cases SET state='withdrawn' WHERE id=?", (k,)
                    )
                    self.log(
                        who["name"],
                        k,
                        "withdrawn",
                        reason=VERSION_CONFLICT,
                        hash=old["hash"],
                        version=a["version"],
                        original_hash=known["hash"],
                        conflicting_hash=article_hash,
                    )
                    return None, None
                if previous is not None and old["hash"] != previous:
                    raise ValueError("stale_source_update")
                if old["epoch"] == self.get("epoch"):
                    saved = strict_json(old["result"])
                    impact = strict_json(old["sig"])["impact"]
                    if "scope_snapshot" in saved:
                        recorded = saved["scope_snapshot"].get(str(impact), [])
                    else:
                        recorded = saved.get("_scope_revision", [])
                    if recorded == self.scope_revision(impact):
                        return old["hash"], None
            if old and old["hash"] != previous:
                raise ValueError("stale_source_update")
            if known and old and old["version"] != a["version"]:
                raise ValueError("obsolete_article_version")
            if old and old["state"] == "preview":
                self.log(
                    who["name"],
                    k,
                    "withdrawn",
                    reason="source_version_update",
                    hash=old["hash"],
                )
            e = self.get("epoch")
            snapshot = {str(i): self.scope_revision(i) for i in (1, 2, 3, None)}
            if problem:
                # Reserve the version without trusting partial text, rights or model inputs.
                a = {
                    "case_id": k,
                    "version": version,
                    "title": "수정 원문 확인 중",
                    "body": "",
                    "local_inference": False,
                    "quotation": False,
                }
                h = digest(["incomplete-source", k, version, e])
            else:
                h = digest(["intake", article_hash, e, snapshot[str(None)]])
            sig = {
                "impact": None,
                "flags": [problem or "waiting_for_model"],
                "p": None,
                "raw": None,
            }
            self.db.execute(
                "INSERT OR IGNORE INTO versions(id,version,hash) VALUES(?,?,?)",
                (k, a["version"], article_hash),
            )
            if known and known["hash"] is None and not problem:
                self.db.execute(
                    "UPDATE versions SET hash=? WHERE id=? AND version=? AND hash IS NULL",
                    (article_hash, k, version),
                )
            state = (
                "intake"
                if a["body"].strip() and a["local_inference"]
                else "unavailable"
            )
            self.db.execute(
                "INSERT OR REPLACE INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)",
                (
                    k,
                    a["version"],
                    h,
                    canonical(a),
                    canonical(
                        {
                            **({"errors": {"input": problem}} if problem else {}),
                            "scope_snapshot": snapshot,
                        }
                    ),
                    canonical(sig),
                    "review",
                    state,
                    None,
                    e,
                    self.clock(),
                ),
            )
            self.log(
                who["name"],
                k,
                "input_received",
                hash=h,
                version=a["version"],
                article=article_hash,
                epoch=e,
                **({"input_error": problem} if problem else {}),
            )
            return h, problem

    def ingest_cached(self, key, article, result, previous=None):
        marker, problem = self._receive(key, article, previous)
        if marker is None:
            raise ValueError("TRG-01 source_version_quarantined")
        if problem:
            return "unavailable"
        return self.submit(key, article, result, marker)

    def live(self, key, a, models, previous=None):
        marker, problem = self._receive(key, a, previous)
        if marker is None:
            raise ValueError("TRG-01 source_version_quarantined")
        if problem:
            return {
                "state": "unavailable",
                "case_id": a["case_id"],
                "hash": marker,
                "result": {"errors": {"input": problem}},
            }
        failure = None
        try:
            if not a["body"].strip() or not a["local_inference"]:
                raise ValueError("input_ineligible")
            if callable(models):
                models = models()
            result = models.process(a, self.should_skip)
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            failure = f"{type(exc).__name__}: {str(exc)[:220]}"
            result = {
                "case_id": a["case_id"],
                "article_hash": digest(a),
                "fingerprint": None,
                "scores": {},
                "errors": {"model": failure},
                "candidate": None,
                "relations": [],
            }
        state = self.submit(key, a, result, marker)
        if failure and a["body"].strip() and a["local_inference"]:
            with self.action(key, {"technical"}, "model_outage", a["case_id"]) as who:
                self.log(who["name"], a["case_id"], "TRG-16", reason=failure)
                if not self.get("stopped"):
                    self.stop_inside(who["name"], "TRG-16 model unavailable")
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
        if getattr(models, "citation_model", None) is not None:
            from .citation import fixed_record

            record = fixed_record(
                d["article"],
                candidate,
                models.citation_model,
                version=models.fingerprint.split(":", 1)[0],
            )
            updated = dict(
                d["result"],
                candidate=candidate,
                citation_record=record,
                relations=[],
                part_relations=None,
                selection={"status": "designated"},
            )
            from .citation import result_preview

            try:
                updated["preview"] = result_preview(d["article"], updated)
            except ValueError as exc:
                updated["preview"] = None
                updated["errors"] = dict(updated.get("errors", {}), evidence=str(exc))
            return self.submit(key, d["article"], updated, expected, designated=True)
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
                    "stopped_scopes": self.scopes(),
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
            for row in self.db.execute("SELECT id,version,hash,state,sig FROM cases"):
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
                    audit_id = digest(["audit", r["hash"]])
                    self.log(
                        who["name"],
                        r["id"],
                        "audit_draw",
                        audit_id=audit_id,
                        version=r["version"],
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
                            "audit_id": audit_id,
                        }
                    )
            return packet

    def audit_label(
        self, key, k, y, istar, exposed, injected, valid, reason, *, audit_id=None
    ):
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
            draws = [
                strict_json(row[0])
                for row in self.db.execute(
                    "SELECT data FROM events WHERE case_id=? AND kind='audit_draw'",
                    (k,),
                )
            ]
            if audit_id is None:
                # Legacy clients provided only a case ID. Never infer an older reference.
                if len(draws) != 1 or draws[0]["hash"] != self.case(k)["hash"]:
                    raise ValueError("unambiguous_frozen_draw_required")
                selected = draws[0]
                audit_id = digest(["audit", selected["hash"]])
            else:
                # Pre-upgrade draw events have exactly the same deterministic packet ID.
                selected = next(
                    (
                        draw
                        for draw in draws
                        if digest(["audit", draw["hash"]]) == audit_id
                    ),
                    None,
                )
                if selected is None:
                    raise ValueError("frozen_draw_required")
            sampled_hash = selected["hash"]
            if self.db.execute(
                "SELECT 1 FROM events WHERE case_id=? AND kind='audit_label' AND json_extract(data,'$.hash')=?",
                (k, sampled_hash),
            ).fetchone():
                raise ValueError("immutable_audit_reference")
            participated = bool(
                self.db.execute(
                    "SELECT 1 FROM reviews WHERE id=? AND hash=? AND person=?",
                    (k, sampled_hash, who["person"]),
                ).fetchone()
            )
            read_before = bool(
                self.db.execute(
                    """SELECT 1 FROM events
                       WHERE case_id=? AND kind='prior_log_access' AND json_extract(data,'$.person')=?
                       AND n >= (SELECT min(n) FROM events
                                 WHERE case_id=? AND json_extract(data,'$.hash')=?)""",
                    (k, who["person"], k, sampled_hash),
                ).fetchone()
            )
            self.log(
                who["name"],
                k,
                "audit_label",
                hash=sampled_hash,
                audit_id=audit_id,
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
            original = self.db.execute(
                "SELECT data FROM events WHERE case_id=? AND kind='route' AND json_extract(data,'$.hash')=? ORDER BY n LIMIT 1",
                (k, draw["hash"]),
            ).fetchone()
            target = strict_json(original[0]).get("target") if original else None
            if z["istar"] == 3 and (ever or target == "preview"):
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
            elif observations.get("repeat_error") and observations.get("repeat_error_kind") != "citation_rejected":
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
                return self.stop_inside(
                    who["name"],
                    reason,
                    observations.get("affected_impacts")
                    if reason in ("TRG-07", "TRG-09", "TRG-14", "TRG-15")
                    else None,
                )

    def restore_reviewer(self, key, person, record):
        with self.action(key, {"lead"}, "restore_reviewer") as who:
            if not record.strip() or person not in self.get("suspended"):
                raise ValueError("retest_required")
            self.set("suspended", [x for x in self.get("suspended") if x != person])
            self.log(who["name"], "", "reviewer_restored", person=person, record=record)
