"""Local single-tenant CLI: atomic publication decisions and append-only events."""

import contextlib
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time
from .citation import VERSIONS as CITATION_VERSIONS, result_preview
from .core import (
    EVIDENCE_VERSION,
    NOTICE,
    canonical,
    digest,
    strict_json,
    validate_article,
)
from .policy import number, initial_crt, route, signals, validate_crt

VERSION_CONFLICT = "TRG-01 same version carries different content"


def token_hash(t):
    return hashlib.sha256(t.encode()).hexdigest()


class Ledger:
    def __init__(self, path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        if not self.path.is_file():
            raise FileNotFoundError(path)
        self.db = sqlite3.connect(self.path, isolation_level=None, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        if self.db.execute("PRAGMA user_version").fetchone()[0] == 0:
            self._upgrade_source_versions()

    def _upgrade_source_versions(self):
        # The original ledger recorded conflicts against the intake or analysis hash.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.db.execute("PRAGMA user_version").fetchone()[0] == 0:
                self.db.execute(
                    "ALTER TABLE versions ADD COLUMN quarantined INTEGER NOT NULL DEFAULT 0"
                )
                self.db.execute(
                    """UPDATE versions SET quarantined=1 WHERE (id,version) IN (
                        SELECT anchor.case_id, json_extract(anchor.data,'$.version')
                        FROM events AS loss JOIN events AS anchor ON anchor.case_id=loss.case_id
                        AND json_extract(anchor.data,'$.hash')=json_extract(loss.data,'$.hash')
                        WHERE loss.kind='withdrawn' AND json_extract(loss.data,'$.reason')=?
                        AND anchor.kind IN ('input_received','route') AND anchor.n<loss.n)""",
                    (VERSION_CONFLICT,),
                )
                self.db.execute(
                    """UPDATE cases SET state='withdrawn' WHERE (id,version) IN
                       (SELECT id,version FROM versions WHERE quarantined=1)"""
                )
                self.db.execute("PRAGMA user_version=1")
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    @classmethod
    def create(cls, dir, simulated=False, clock=time.time):
        path = Path(dir)
        path.mkdir(mode=0o700, parents=True, exist_ok=False)
        db = sqlite3.connect(path / "ledger.sqlite")
        db.executescript("""
          PRAGMA journal_mode=WAL;
          CREATE TABLE settings(k TEXT PRIMARY KEY,v TEXT NOT NULL);
          CREATE TABLE actors(name TEXT PRIMARY KEY,person TEXT,role TEXT,token TEXT UNIQUE);
          CREATE TABLE cases(id TEXT PRIMARY KEY,version TEXT,hash TEXT,article TEXT,result TEXT,
              sig TEXT,target TEXT,state TEXT,preview TEXT,epoch INTEGER,queued REAL,first_at REAL);
          CREATE TABLE versions(id TEXT,version TEXT,hash TEXT,quarantined INTEGER NOT NULL DEFAULT 0,
              PRIMARY KEY(id,version));
          CREATE TABLE reviews(id TEXT,hash TEXT,epoch INTEGER,person TEXT,role TEXT,judgment TEXT,
              locked REAL,revealed REAL,decision TEXT,reason TEXT,PRIMARY KEY(id,hash,epoch,person,role));
          CREATE TABLE events(n INTEGER PRIMARY KEY,ts REAL,actor TEXT,case_id TEXT,kind TEXT,data TEXT);
          CREATE TABLE incidents(id TEXT PRIMARY KEY,scope TEXT,epoch INTEGER,started REAL,affected TEXT,closed REAL);
          CREATE TABLE crt_ids(id TEXT PRIMARY KEY,hash TEXT);
          PRAGMA user_version=1;
        """)
        crt = initial_crt()
        settings = {
            "crt": crt,
            "phase": 0,
            "epoch": 0,
            "stopped": False,
            "available": True,
            "grant": None,
            "simulated": simulated,
            "challengers": [],
            "suspended": [],
        }
        db.executemany(
            "INSERT INTO settings VALUES(?,?)",
            [(k, canonical(v)) for k, v in settings.items()],
        )
        db.execute("INSERT INTO crt_ids VALUES(?,?)", (crt["id"], digest(crt)))
        for alias, person, role in [
            ("tech", "hyeongi", "technical"),
            ("lead", "hyeongi", "lead"),
            ("primary", "mingeon", "primary"),
        ]:
            token = secrets.token_urlsafe(32)
            db.execute(
                "INSERT INTO actors VALUES(?,?,?,?)",
                (alias, person, role, token_hash(token)),
            )
            with os.fdopen(
                os.open(
                    path / (alias + ".key"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                ),
                "w",
            ) as f:
                f.write(token)
        db.commit()
        db.close()
        return cls(path / "ledger.sqlite", clock)

    def close(self):
        self.db.close()

    def get(self, k):
        return strict_json(
            self.db.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()[0]
        )

    def set(self, k, v):
        self.db.execute("UPDATE settings SET v=? WHERE k=?", (canonical(v), k))

    def log(self, who, case, event, **data):
        self.db.execute(
            "INSERT INTO events(ts,actor,case_id,kind,data) VALUES(?,?,?,?,?)",
            (self.clock(), who, case, event, canonical(data)),
        )

    @contextlib.contextmanager
    def action(self, key, roles, kind, case=""):
        self.db.execute("BEGIN IMMEDIATE")
        who = self.db.execute(
            "SELECT * FROM actors WHERE token=?", (token_hash(key),)
        ).fetchone()
        try:
            if not who or who["role"] not in roles:
                raise PermissionError("TRG-04 unauthorized")
            yield who
        except (PermissionError, ValueError, KeyError) as exc:
            self.db.rollback()
            self.db.execute("BEGIN IMMEDIATE")
            self.log(
                who["name"] if who else "unknown",
                case,
                "denied",
                operation=kind,
                reason=str(exc),
            )
            self.db.commit()
            raise
        except BaseException:
            self.db.rollback()
            raise
        else:
            self.db.commit()

    def case(self, k):
        row = self.db.execute("SELECT * FROM cases WHERE id=?", (k,)).fetchone()
        if not row:
            raise ValueError("unknown_case")
        d = dict(row)
        for field in ("article", "sig", "preview", "result"):
            d[field] = strict_json(d[field]) if d[field] is not None else None
        return d

    def source_version(self, case_id, version):
        return self.db.execute(
            "SELECT hash,quarantined FROM versions WHERE id=? AND version=?",
            (case_id, version),
        ).fetchone()

    def event_rows(self, key, k=None):
        with self.action(key, {"primary", "lead", "technical"}, "logs", k or "") as who:
            # A detailed audit-log view is provenance, not a blind review screen.
            for row in self.db.execute(
                "SELECT id,hash FROM cases" + (" WHERE id=?" if k else ""),
                (k,) if k else (),
            ).fetchall():
                self.log(
                    who["name"],
                    row["id"],
                    "prior_log_access",
                    person=who["person"],
                    hash=row["hash"],
                )
            query = (
                "SELECT * FROM events"
                + (" WHERE case_id=?" if k else "")
                + " ORDER BY n"
            )
            return [
                dict(r, data=strict_json(r["data"]))
                for r in self.db.execute(query, (k,) if k else ())
            ]

    def bump(self):
        self.set("epoch", self.get("epoch") + 1)
        # Committed releases must also fail a subsequent read when their epoch is stale.

    def configure(self, key, crt, phase, challengers=(), *, expected_crt=None):
        with self.action(key, {"lead"}, "configure") as who:
            if expected_crt is not None and digest(self.get("crt")) != expected_crt:
                raise ValueError("active_crt_changed")
            validate_crt(crt)
            if phase not in (0, 1, 2):
                raise ValueError("external_operation_unapproved")
            for c in challengers:
                validate_crt(c)
                invariant = set(crt) - {
                    "id", "thresholds", "priority", "provenance", "repeated_citation_groups",
                }
                if any(c[k] != crt[k] for k in invariant):
                    raise ValueError("shadow_must_share_models_and_mandatory_controls")
            for c in [crt, *challengers]:
                old = self.db.execute(
                    "SELECT hash FROM crt_ids WHERE id=?", (c["id"],)
                ).fetchone()
                if old and old[0] != digest(c):
                    raise ValueError("immutable_crt_id")
                self.db.execute(
                    "INSERT OR IGNORE INTO crt_ids VALUES(?,?)", (c["id"], digest(c))
                )
            self.set("crt", crt)
            self.set("challengers", list(challengers))
            self.set("phase", phase)
            self.bump()
            self.set("grant", None)
            self.log(
                who["name"],
                "",
                "configure",
                crt=digest(crt),
                phase=phase,
                epoch=self.get("epoch"),
            )

    def authorize(self, key, scope, until, cap, audit_due, evidence):
        from .evaluation import verify_release

        with self.action(key, {"lead"}, "authorize") as who:
            now = self.clock()
            crt = self.get("crt")
            if (
                self.get("stopped")
                or any(self.scope_stopped(i) for i in scope)
                or self.get("phase") != 2
                or not scope
                or any(type(i) != int or i not in (1, 2, 3) for i in scope)
            ):
                raise ValueError("invalid_scope_or_phase")
            if type(cap) != int or cap <= 0 or not (now < audit_due <= until):
                raise ValueError("invalid_time_or_cap")
            if not verify_release(evidence, crt, self.get("simulated"), scope):
                raise ValueError("TRG-05 independent_release_evidence_missing")
            if not self.get("simulated"):
                recovery = evidence["oversight"]
                minutes = recovery.get("net_recovery_minutes")
                per_article = recovery.get("conservative_minutes_per_article")
                if (
                    not number(minutes)
                    or not number(per_article)
                    or min(minutes, per_article) <= 0
                    or cap > int(minutes / per_article)
                ):
                    raise ValueError("TRG-17 cap_exceeds_documented_recovery_capacity")
                stored = self.db.execute(
                    "SELECT 1 FROM events WHERE kind='verified_release' AND json_extract(data,'$.evidence')=? AND json_extract(data,'$.epoch')=?",
                    (digest(evidence), self.get("epoch")),
                ).fetchone()
                if not stored:
                    raise ValueError("signed_sealed_run_not_registered")
            routes = (
                {str(i): ["none"] if i == 3 else ["none", "preview"] for i in scope}
                if self.get("simulated")
                else evidence["oversight"].get("allowed_routes", {})
            )
            if set(routes) != {str(i) for i in scope} or any(
                not actions
                or not isinstance(actions, list)
                or any(a not in ("none", "preview") for a in actions)
                or (i == "3" and "preview" in actions)
                for i, actions in routes.items()
            ):
                raise ValueError("unverified_publication_route")
            self.bump()
            self.set(
                "grant",
                dict(
                    scope=sorted(set(scope)),
                    until=until,
                    remaining=cap,
                    routes=routes,
                    audit_due=audit_due,
                    evidence=digest(evidence),
                    used=0,
                ),
            )
            self.log(
                who["name"],
                "",
                "scope_approval",
                epoch=self.get("epoch"),
                evidence=digest(evidence),
                scope=scope,
            )

    def scopes(self):
        return [
            row[0]
            for row in self.db.execute(
                "SELECT scope FROM incidents WHERE closed IS NULL"
            )
        ]

    def scope_stopped(self, impact):
        return any(
            v == "global" or impact is None or impact in strict_json(v)
            for v in self.scopes()
        )

    def scope_revision(self, impact):
        return [
            r["id"]
            for r in self.db.execute(
                "SELECT id,scope FROM incidents WHERE scope!='global' ORDER BY started,id"
            )
            if impact is None or impact in strict_json(r["scope"])
        ]

    def stop_inside(self, actor, reason, scope=None):
        scope = sorted(set(scope)) if scope is not None else None
        if scope is not None and (
            not scope or any(type(i) != int or i not in (1, 2, 3) for i in scope)
        ):
            raise ValueError("invalid_incident_scope")
        records = self.db.execute(
            "SELECT id,state,sig FROM cases ORDER BY id"
        ).fetchall()
        current = {r["id"]: r for r in records}

        def matches(impact):
            return scope is None or impact is None or impact in scope

        # Include older versions of the same case that once traversed the scope.
        affected = {
            r["id"] for r in records if matches(strict_json(r["sig"])["impact"])
        }
        for e in self.db.execute("SELECT case_id,data FROM events WHERE kind='route'"):
            if matches(strict_json(e["data"]).get("impact")):
                affected.add(e["case_id"])
        affected = sorted(affected)
        incident = "INC-" + secrets.token_hex(6)
        if scope is None:
            self.set("stopped", True)
            self.bump()
            self.set("grant", None)
        else:
            grant = self.get("grant")
            if grant:
                grant["scope"] = [i for i in grant["scope"] if i not in scope]
                self.set("grant", grant if grant["scope"] else None)
        self.db.execute(
            "INSERT INTO incidents VALUES(?,?,?,?,?,NULL)",
            (
                incident,
                "global" if scope is None else canonical(scope),
                self.get("epoch"),
                self.clock(),
                canonical(affected),
            ),
        )
        for k in affected:
            if current[k]["state"] == "preview" and matches(
                strict_json(current[k]["sig"])["impact"]
            ):
                self.db.execute("UPDATE cases SET state='withdrawn' WHERE id=?", (k,))
                self.log(actor, k, "withdrawn", reason=reason, incident=incident)
        self.log(
            actor,
            "",
            "stop",
            reason=reason,
            incident=incident,
            affected=affected,
            scope=scope,
            epoch=self.get("epoch"),
        )
        return incident

    def stop(self, key, reason, scope=None):
        with self.action(key, {"technical", "primary", "lead"}, "stop") as who:
            if not reason.strip():
                raise ValueError("reason_required")
            return self.stop_inside(who["name"], reason, scope)

    def resume(self, key, incident, checks):
        with self.action(key, {"lead"}, "resume") as who:
            opened = self.db.execute(
                "SELECT scope FROM incidents WHERE id=? AND closed IS NULL", (incident,)
            ).fetchone()
            if not opened:
                raise ValueError("unknown_open_incident")
            if not isinstance(checks, dict) or not all(
                isinstance(checks.get(k), str) and checks[k].strip()
                for k in ("cause", "retest", "reader_check", "remaining")
            ):
                raise ValueError("TRG-06 missing_recovery_record")
            self.db.execute(
                "UPDATE incidents SET closed=? WHERE id=?", (self.clock(), incident)
            )
            if opened["scope"] == "global" and "global" not in self.scopes():
                self.set("stopped", False)
                self.set("phase", 1)
                self.set("grant", None)
                self.bump()
            self.log(
                who["name"],
                "",
                "recovery",
                incident=incident,
                evidence=checks,
                phase=self.get("phase"),
            )

    def availability(self, key, value):
        with self.action(key, {"lead", "primary"}, "availability") as who:
            if type(value) != bool:
                raise ValueError("boolean_required")
            self.set("available", value)
            self.log(who["name"], "", "availability", available=value)

    def _queue_work(self, *, reprocess=False):
        """Select work against the same global and scoped revisions as review()."""
        epoch = self.get("epoch")
        states = (
            "('intake','pending','second','ready')"
            if reprocess
            else "('pending','second')"
        )
        query = f"""SELECT id AS case_id,version,hash,epoch,state,queued AS since,
                           json_extract(sig,'$.impact') AS impact,
                           json_extract(sig,'$.p') AS probability,
                           json_array_length(sig,'$.flags') AS flagged,
                           CASE WHEN state='intake' THEN json_extract(result,'$.scope_snapshot.None')
                                ELSE json_extract(result,'$._scope_revision') END AS revision
                    FROM cases WHERE state IN {states}"""
        params = ()
        if not reprocess:
            query += " AND epoch=?"
            params = (epoch,)
        scopes = {}
        for row in self.db.execute(query, params):
            outdated = row["epoch"] != epoch
            if not outdated:
                impact = row["impact"]
                if impact not in scopes:
                    scopes[impact] = (
                        self.scope_revision(impact),
                        self.scope_stopped(impact),
                    )
                current, paused = scopes[impact]
                outdated = strict_json(row["revision"] or "[]") != current
                if not reprocess and paused:
                    continue
            if outdated == reprocess:
                yield row

    def blocked(self, exclude_automatic=None):
        if self.get("stopped"):
            return "scope_stopped"
        if not self.get("available"):
            return "TRG-03"
        crt = self.get("crt")
        deadline = self.clock() - crt["wait_seconds"]
        count = 0
        for row in self._queue_work():
            if row["case_id"] == exclude_automatic:
                continue
            count += 1
            if count >= crt["queue_limit"] or row["since"] < deadline:
                return "TRG-03"

    def grant_ok(self, i, decision):
        g = self.get("grant")
        return (
            g
            and i in g["scope"]
            and decision in g["routes"].get(str(i), [])
            and not self.scope_stopped(i)
            and self.clock() < min(g["until"], g["audit_due"])
            and g["remaining"] > 0
        )

    def publish(self, item, actor, decision, automatic=False):
        k = item["id"]
        i = item["sig"]["impact"]
        why = self.blocked(k if automatic else None)
        if (
            item["epoch"] != self.get("epoch")
            or self.get("phase") == 0
            or self.scope_stopped(i)
            or item["result"].get("_scope_revision", []) != self.scope_revision(i)
        ):
            raise ValueError(why or "stale_or_shadow")
        if why:
            if automatic:
                raise ValueError(why)
            self.db.execute("UPDATE cases SET state='ready' WHERE id=?", (k,))
            self.log(
                actor,
                k,
                "approved_held",
                action=decision,
                hash=item["hash"],
                reason=why,
            )
            return
        if (
            not item["article"]["body"].strip()
            or not item["article"]["local_inference"]
        ):
            raise ValueError("input_ineligible")
        if automatic and (
            self.get("phase") != 2
            or not self.grant_ok(i, decision)
            or item["sig"]["flags"]
            or route(item["sig"], self.get("crt")["thresholds"]) != decision
            or (decision == "preview" and i == 3)
        ):
            raise ValueError("TRG-17 automatic_decision_blocked")
        if decision == "preview":
            if not item["article"]["quotation"]:
                raise ValueError("quotation_not_authorized")
            if (
                item["preview"] is None
                or result_preview(item["article"], item["result"]) != item["preview"]
            ):
                raise ValueError("evidence_check_failed")
        if automatic:
            g = self.get("grant")
            g["remaining"] -= 1
            g["used"] += 1
            self.set("grant", g)
        self.db.execute(
            "UPDATE cases SET state=?,first_at=coalesce(first_at,?) WHERE id=?",
            (decision, self.clock(), k),
        )
        self.log(
            actor,
            k,
            "commit",
            action=decision,
            automatic=automatic,
            epoch=item["epoch"],
            hash=item["hash"],
            version=item["version"],
            crt=self.get("crt")["id"],
        )

    def submit(self, key, a, r, expected=None, designated=False):
        validate_article(a)
        k = a["case_id"]
        with self.action(
            key, {"primary", "lead"} if designated else {"technical"}, "submit", k
        ) as who:
            if r.get("case_id") != k or r.get("article_hash") != digest(a):
                raise ValueError("article_hash_mismatch")
            prior = self.source_version(k, a["version"])
            if prior and prior["quarantined"]:
                raise ValueError("TRG-01 source_version_quarantined")
            if prior and prior["hash"] != digest(a):
                raise ValueError("TRG-01 version_reused")
            self.db.execute(
                "INSERT OR IGNORE INTO versions(id,version,hash) VALUES(?,?,?)",
                (k, a["version"], digest(a)),
            )
            old = self.db.execute("SELECT * FROM cases WHERE id=?", (k,)).fetchone()
            crt = self.get("crt")
            e = self.get("epoch")
            s = signals(r, crt)
            target = route(s, crt["thresholds"])
            pr = None
            try:
                pr = result_preview(a, r)
            except (ValueError, TypeError):
                pass
            revision = self.scope_revision(s["impact"])
            r = dict(r, _scope_revision=revision)
            verifier = str(r.get("fingerprint", "")).split(":", 1)[0]
            evidence_version = (
                verifier if verifier in CITATION_VERSIONS else EVIDENCE_VERSION
            )
            bundle = digest(
                [
                    evidence_version,
                    revision,
                    digest(a),
                    r.get("fingerprint"),
                    s,
                    r.get("candidate"),
                    r.get("relations"),
                    r.get("part_relations"),
                    *([r["citation_record"]] if "citation_record" in r else []),
                    crt,
                    e,
                ]
            )
            if old and (old["state"] == "intake" or old["version"] == a["version"]):
                saved = strict_json(old["result"])
                if "scope_snapshot" in saved:
                    prior_revision = saved["scope_snapshot"].get(str(s["impact"]), [])
                    current_revision = revision
                else:
                    prior_revision = saved.get("_scope_revision", [])
                    current_revision = self.scope_revision(
                        strict_json(old["sig"])["impact"]
                    )
                if old["epoch"] != e or prior_revision != current_revision:
                    raise ValueError("stale_epoch_during_inference")
            if old and old["hash"] == bundle and expected in (None, old["hash"]):
                return old["state"]
            if old and (expected != old["hash"]):
                raise ValueError("stale_replacement_requires_current_hash")
            if designated:
                if (
                    not old
                    or old["state"] not in ("pending", "second", "held")
                    or a["version"] != old["version"]
                    or e != old["epoch"]
                ):
                    raise ValueError("not_designatable")
                rec = self.db.execute(
                    "SELECT 1 FROM reviews WHERE id=? AND hash=? AND epoch=? AND person=? AND revealed IS NOT NULL",
                    (k, expected, e, who["person"]),
                ).fetchone()
                if not rec:
                    raise ValueError("lock_and_reveal_before_designation")
                self.log(
                    who["name"],
                    k,
                    "designation_rechecked",
                    old_hash=expected,
                    new_hash=bundle,
                    valid=bool(pr),
                )
            if old and old["version"] != a["version"] and prior:
                raise ValueError("obsolete_article_version")
            if old and old["state"] == "preview":
                self.log(
                    who["name"], k, "withdrawn", reason="replacement", hash=old["hash"]
                )
            state = "pending"
            if not a["local_inference"] or not a["body"].strip():
                state = "unavailable"
            elif self.get("phase") == 0:
                state = "shadow"
            elif target != "none" and not pr and s["impact"] == 1 and not s["flags"]:
                state = "unavailable"
            self.db.execute(
                """INSERT OR REPLACE INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)""",
                (
                    k,
                    a["version"],
                    bundle,
                    canonical(a),
                    canonical(r),
                    canonical(s),
                    target,
                    state,
                    canonical(pr) if pr else None,
                    e,
                    self.clock(),
                ),
            )
            self.log(
                who["name"],
                k,
                "route",
                article=digest(a),
                hash=bundle,
                version=a["version"],
                fingerprint=r.get("fingerprint"),
                evidence_version=evidence_version,
                target=target,
                flags=s["flags"],
                evidence_error=(r.get("errors") or {}).get("evidence"),
                impact=s["impact"],
                p=s["p"],
                crt=crt["id"],
                epoch=e,
                state=state,
                shadows={
                    c["id"]: route(signals(r, c), c["thresholds"])
                    for c in self.get("challengers")
                },
            )
            if (
                not designated
                and self.get("phase") == 2
                and state == "pending"
                and target in ("none", "preview")
                and self.grant_ok(s["impact"], target)
                and not self.blocked(k)
                and (target == "none" or (pr and a["quotation"]))
            ):
                self.publish(self.case(k), who["name"], target, True)
                return target
            return state

    def blind(self, key, k):
        with self.action(key, {"primary", "lead"}, "blind", k):
            d = self.case(k)
            return {
                "article": d["article"],
                "request": d["sig"]["flags"] or ["policy_review"],
                "hash": d["hash"],
            }

    def review(self, key, k, expected, op, value="", reason=""):
        with self.action(key, {"primary", "lead"}, "review_" + op, k) as who:
            d = self.case(k)
            role = who["role"]
            person = who["person"]
            e = d["epoch"]
            if (
                e != self.get("epoch")
                or d["hash"] != expected
                or self.get("phase") == 0
                or self.scope_stopped(d["sig"]["impact"])
                or d["result"].get("_scope_revision", [])
                != self.scope_revision(d["sig"]["impact"])
            ):
                raise ValueError("stale_or_shadow")
            if d["state"] not in ("pending", "second"):
                raise ValueError("not_in_review")
            if person in self.get("suspended"):
                raise PermissionError("TRG-13 review_permission_suspended")
            second = d["state"] == "second"
            slot = "second" if second else "primary"
            if second and (
                role != "lead"
                or self.db.execute(
                    "SELECT 1 FROM reviews WHERE id=? AND hash=? AND epoch=? AND role='primary' AND person=?",
                    (k, expected, e, person),
                ).fetchone()
            ):
                raise PermissionError("self_or_unavailable_second")
            ids = (k, expected, e, person, slot)
            wh = "id=? AND hash=? AND epoch=? AND person=? AND role=?"
            rec = self.db.execute("SELECT * FROM reviews WHERE " + wh, ids).fetchone()
            if op == "lock":
                exposed = self.db.execute(
                    "SELECT 1 FROM events WHERE case_id=? AND kind='prior_log_access' AND json_extract(data,'$.hash')=? AND json_extract(data,'$.person')=?",
                    (k, expected, person),
                ).fetchone()
                if exposed:
                    raise ValueError("prior_detail_access_prevents_blind_lock")
                if (
                    value not in ("none", "preview", "hold")
                    or rec
                    or not reason.strip()
                ):
                    raise ValueError("immutable_initial_judgment_or_missing_reason")
                self.db.execute(
                    "INSERT INTO reviews VALUES(?,?,?,?,?,?,?,NULL,NULL,NULL)",
                    (*ids, value, self.clock()),
                )
                self.log(
                    who["name"], k, "locked", hash=expected, slot=slot, reason=reason
                )
            elif op == "reveal":
                if not rec or rec["revealed"] is not None:
                    raise ValueError("lock_required_before_reveal")
                self.db.execute(
                    "UPDATE reviews SET revealed=? WHERE " + wh, (self.clock(), *ids)
                )
                self.log(who["name"], k, "revealed", hash=expected, slot=slot)
                revealed = {
                    "signals": d["sig"],
                    "preview": d["preview"],
                    "candidate": d["result"].get("candidate"),
                }
                if ":docp1-v1:" in str(d["result"].get("fingerprint", "")):
                    from .citation import parts_of

                    result = d["result"]
                    generation = result.get("generation") or {}
                    revealed["evidence_review"] = {
                        "article_version": d["article"]["version"],
                        "title_parts": [
                            dict(part=i, **part)
                            for i, part in enumerate(parts_of(d["article"]["title"]), 1)
                        ],
                        "proposed_links": generation.get("links")
                        or generation.get("first_links", []),
                        "verified_links": (d["preview"] or {}).get("coverage", []),
                        "failure": result.get("errors", {}).get("evidence")
                        or result.get("errors", {}).get("generate")
                        or result.get("errors", {}).get("selection"),
                    }
                return revealed
            elif op == "decide":
                if (
                    not rec
                    or rec["revealed"] is None
                    or rec["decision"]
                    or value not in ("none", "preview", "hold")
                    or not reason.strip()
                ):
                    raise ValueError("decision_requires_fresh_lock_and_reveal")
                if not second:
                    competing = self.db.execute(
                        "SELECT 1 FROM reviews WHERE id=? AND hash=? AND epoch=? AND role='primary' AND decision IS NOT NULL",
                        (k, expected, e),
                    ).fetchone()
                    if competing:
                        raise ValueError("primary_already_decided")
                if value == "preview" and (
                    not d["preview"] or not d["article"]["quotation"]
                ):
                    raise ValueError("evidence_or_rights_missing")
                self.db.execute(
                    "UPDATE reviews SET decision=?,reason=? WHERE " + wh,
                    (value, reason, *ids),
                )
                self.log(
                    who["name"],
                    k,
                    "human_decision",
                    value=value,
                    slot=slot,
                    hash=expected,
                    reason=reason,
                )
                prob = d["sig"]["p"] if d["sig"]["p"] is not None else d["sig"]["raw"]
                ai = None if prob is None else ("preview" if prob >= 0.5 else "none")
                conflict = ai is not None and (rec["judgment"] != ai or value != ai)
                if second:
                    first = self.db.execute(
                        "SELECT decision FROM reviews WHERE id=? AND hash=? AND epoch=? AND role='primary' AND decision IS NOT NULL",
                        (k, expected, e),
                    ).fetchone()
                    if not first or first[0] != value:
                        value = "hold"
                if value == "hold":
                    self.db.execute("UPDATE cases SET state='held' WHERE id=?", (k,))
                elif not second and conflict:
                    self.db.execute("UPDATE cases SET state='second' WHERE id=?", (k,))
                    self.log(who["name"], k, "TRG-12", hash=expected)
                else:
                    self.publish(d, who["name"], value)
            else:
                raise ValueError("unknown_review_operation")
            return self.case(k)["state"]

    def reader(self, k):
        self.db.execute("BEGIN")
        try:
            d = self.case(k)
            state = d["state"]
            result = {
                "case_id": k,
                "version": d["version"],
                "title": d["article"]["title"],
                "original_available": True,
                "notice": NOTICE,
                "appeal": "clue appeal",
            }
            loss = None
            if state == "withdrawn" or (
                state == "preview"
                and (d["epoch"] != self.get("epoch") or self.get("stopped"))
            ):
                loss = self._first_loss_of_last_display(k)
                if loss and loss["previous_version"] == d["version"]:
                    result.update(
                        state="withdrawn", reason=loss["reason"], time=loss["time"]
                    )
                else:
                    # A source conflict can also withdraw a version that was never shown.
                    last = self.db.execute(
                        """SELECT ts,json_extract(data,'$.reason') AS reason FROM events
                           WHERE case_id=? AND kind='withdrawn' AND json_extract(data,'$.hash')=?
                           ORDER BY n DESC LIMIT 1""",
                        (k, d["hash"]),
                    ).fetchone()
                    reason = (
                        "같은 기사 버전의 원문이 달라 분석을 내렸습니다."
                        if last and last["reason"] == VERSION_CONFLICT
                        else "분석을 철회했습니다."
                    )
                    result.update(
                        state="withdrawn",
                        reason=reason,
                        time=last["ts"] if last else None,
                    )
            elif state == "preview":
                result.update(state="preview", preview=d["preview"])
            elif state == "unavailable":
                result.update(state="unavailable", reason="분석 제공 조건 미충족")
            else:
                result.update(state="none")
            if (
                result["state"] != "preview"
                and self.db.execute(
                    "SELECT 1 FROM versions WHERE id=? AND version<>? LIMIT 1",
                    (k, d["version"]),
                ).fetchone()
            ):
                loss = loss or self._first_loss_of_last_display(k)
                if loss and loss["previous_version"] != d["version"]:
                    result["correction"] = loss
            return result
        finally:
            self.db.commit()

    def _first_loss_of_last_display(self, case_id):
        exposure = self.db.execute(
            """SELECT n,json_extract(data,'$.version') AS version,json_extract(data,'$.epoch') AS epoch
               FROM events
               WHERE case_id=? AND kind='commit' AND json_extract(data,'$.action')='preview'
               ORDER BY n DESC LIMIT 1""",
            (case_id,),
        ).fetchone()
        if not exposure:
            return None
        removed = self.db.execute(
            """SELECT kind,ts,json_extract(data,'$.reason') AS reason FROM events
               WHERE n>? AND ((case_id=? AND kind='withdrawn') OR
                    (case_id='' AND kind IN ('configure','scope_approval','stop')
                    AND json_extract(data,'$.epoch')>?))
               ORDER BY n LIMIT 1""",
            (exposure["n"], case_id, exposure["epoch"]),
        ).fetchone()
        if not removed:
            return None
        if removed["kind"] != "withdrawn":
            reason = "판정 기준 또는 공개 권한이 바뀌어 이전 설명을 내렸습니다."
        elif removed["reason"] == "source_version_update":
            reason = "기사가 수정되어 이전 버전의 설명을 내렸습니다."
        elif removed["reason"] == VERSION_CONFLICT:
            reason = "같은 기사 버전의 원문이 달라 분석을 내렸습니다."
        else:
            reason = "이전 설명을 철회했습니다."
        return {
            "previous_version": exposure["version"],
            "time": removed["ts"],
            "reason": reason,
        }

    def original(self, k):
        row = self.db.execute(
            """SELECT c.article,c.version,v.quarantined FROM cases c
               JOIN versions v ON v.id=c.id AND v.version=c.version WHERE c.id=?""",
            (k,),
        ).fetchone()
        if not row:
            raise ValueError("unknown_case")
        article = strict_json(row["article"])
        result = dict(
            case_id=k,
            source_version=row["version"],
            open_in_originating_news_service=True,
        )
        if article["quotation"] and not row["quarantined"]:
            result["original"] = article["body"]
        return result

    def appeal(self, k, reason):
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
            raise ValueError("appeal_reason_required")
        self.case(k)
        self.log("reader", k, "appeal", reason=reason)

    def queue(self, key, *, reprocess=False):
        with self.action(key, {"primary", "lead", "technical"}, "queue"):
            rows = list(self._queue_work(reprocess=reprocess))
            if reprocess:
                rows.sort(key=lambda r: (r["since"], r["case_id"]))
                fields = ("case_id", "version", "hash", "epoch", "state", "since")
            else:
                rows.sort(
                    key=lambda r: (
                        not r["flagged"],
                        abs(
                            (r["probability"] if r["probability"] is not None else 0.5)
                            - 0.5
                        ),
                        r["since"],
                        r["case_id"],
                    )
                )
                fields = ("case_id", "state", "since")
            return [{field: row[field] for field in fields} for row in rows]
