"""Bind each local app to its own V8.4 detector, V8.5 journal and incident stream."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from math import ceil
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, Lock, RLock
import time
from uuid import uuid4

import httpx

from ops84.extract import fingerprint
from ops84.policy import FIELDS, compile_policy
from ops85.patterns import template
from ops85.stream import Learner
from ops87.otel import TraceMap
from ops87.signals import diagnose, persistence
from ops88.agents import coordinate
from ops88.reasoning import finding
from ops9.shadow import Planner, pressure
from ops92.envelope import as_record,prepare
from ops92.metrics import Metrics
from ops932.operations import identity,lookup,observe,scope
from .agent import Host, Inbox, endpoint, probe
from .forecasts import Forecasts
from .guidance import RECOVERY_COUNT, provenance
from .investigate import analysis, observations
from .operations import expire, prioritize, triage
from .predictions import baseline, first_signal, incident_summary
from .queues import LivePlanner,explain_limit,queue_report

BUILTIN = "aiops"
DEFAULTS = {"cpu":90, "ram":90, "disk":95}
MAX_APPS = 16


def signal_family(reason, report):
    if reason in ("Connexion impossible","Délai de connexion dépassé"):
        return "transport"
    if reason.startswith("HTTP "):
        return "http_"+reason[5]+"xx"
    if "observed" in report:
        return "host"
    if report.get("database",{}).get("mechanism"):
        return "relation_lock"
    return reason


def signal_change(service, family, reason, report, at):
    fields = report.get("latest_fields",{})
    signal = dict(category=family,reason=reason,at=at,field=None,value=None,threshold=None)
    if family.startswith("http_"):
        signal.update(field="status",value=fields.get("status"))
    elif family=="relation_lock":
        db = report["database"]
        signal.update(field="lock_wait_ms",value=db["lock_wait_ms"],threshold=db["limit_ms"])
    elif family!="transport":
        rules = [v for v in report.get("evidence",{}).values() if v["service"]==service and v["breach"]]
        rule = next((v for v in rules if v["metric"]==reason),rules[0] if rules else None)
        if rule:
            signal.update(field=FIELDS[rule["metric"]],value=rule["observed"],threshold=rule["threshold"],
                          comparator=rule["comparator"])
    return signal


def http_policy(key, threshold):
    with TemporaryDirectory() as tmp:
        doc = Path(tmp)/"http.md"
        doc.write_text(f"Service http v1\nRequest timeout: {threshold} ms\nError rate must not exceed 2%.\n"
                       "Check: Vérifier la disponibilité de la route et les dépendances du serveur.",
                       encoding="utf8")
        return compile_policy([doc], f"local/live/http/{key}")


def percentile(data):
    return sorted(data)[ceil(.95*len(data))-1] if data else None


class Application:
    def __init__(self, home, config):
        self.config = config
        self.key, self.policy = config["key"], config["policy"]
        self.home = home/"learning"/self.key/fingerprint(self.policy)
        self.learner = Learner(self.policy, self.home)
        self.inbox = Inbox(home/"inbox"/(self.key+".jsonl"))
        self.samples = deque(maxlen=2048)
        self.recent = deque(maxlen=12)
        with self.learner.journal.transaction() as (db, _, _):
            for row in db.execute("SELECT ref,body,phase FROM windows ORDER BY end DESC,rowid DESC LIMIT 12"):
                self.recent.append(dict(**json.loads(row["body"]),ref=row["ref"],phase=row["phase"]))
        self.last = {}
        self.rate_onsets = {}
        self.errors = 0
        self.graph = TraceMap()
        self.planner = LivePlanner()
        self.identities = {}
        self.transport = Lock()
        self.client = None

    def close(self):
        with self.transport:
            if self.client:
                self.client.close()
                self.client = None

    def closed(self, summaries):
        self.recent.extendleft(summaries)

    def learning(self):
        items = list(self.recent)
        result = []
        for i,item in enumerate(items):
            service = item["window"]["service"]
            previous = next((p for p in items[i+1:] if p["window"]["service"] == service), None)
            result.append(dict(**item, persistence=persistence(item, previous)))
        return result

    def describe(self, now):
        config = self.config
        last = self.samples[-1] if self.samples else None
        recent = [s for s in self.samples if s["at"] > now-60]
        statuses = [s["status"] for s in recent if s.get("status") is not None]
        checks = [s for s in recent if s.get("probe_failed") is not None]
        contract = [s for s in recent if s.get("contract_status") is not None]
        failures = sum(s>=500 for s in statuses)
        services = []
        for name, node in self.policy["nodes"].items():
            if node["kind"] not in ("service", "worker"):
                continue
            sample = self.last.get(name)
            age = now-sample["at"] if sample else None
            status = "waiting" if not sample else "stale" if age > (10 if config["url"] else 60) else sample["state"]
            services.append(dict(name=name, version=node["version"], status=status,
                                 at=sample["at"] if sample else None, fields=sample["fields"] if sample else {}))
        return dict(key=self.key, name=config["name"], url=config["url"], namespace=self.policy["namespace"],
                    at=last["at"] if last else None, services=services, count=len(recent), rejected=self.errors,
                    p95=percentile([s["duration_ms"] for s in recent if "duration_ms" in s]),
                    error_rate=failures/len(statuses) if statuses else None,
                    server_errors=failures,responses=len(statuses),
                    probe_failures=sum(s["probe_failed"] for s in checks),probe_count=len(checks),
                    contract_errors=sum(s["contract_status"]>=500 for s in contract),contract_count=len(contract),
                    transports=sum(bool(s.get("probe_error")) for s in checks),
                    checks=len(self.policy["checks"]), gaps=len(self.policy["gaps"]))


class Monitor:
    def __init__(self, home, port, clock=time.time, advisor="off", *, legacy_fifo=False,transport="direct"):
        if transport not in ("direct","kafka"):
            raise ValueError("Unknown transport")
        self.stream = self.projection_db = None
        self.transport = transport
        self.home, self.clock = home, clock
        self.legacy_fifo = legacy_fifo
        self.advisor = advisor
        self.metrics = Metrics()
        self.ready = Event()
        self.host = Host()
        self.lock = RLock()
        self.stop = Event()
        self.apps = {}
        self.logs = deque(maxlen=1500)
        self.incidents = {}
        self.active = {}
        self.confirmations = {}
        self.pending_fields = set()
        self.streaks = {}
        self.onsets = {}
        self.warnings = {}
        self.started = self.clock()
        self.db = home/"workspace.sqlite"
        (home/"inbox").mkdir(exist_ok=True, parents=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS apps(key TEXT PRIMARY KEY, config TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY, body TEXT)")
            self.apps[BUILTIN] = Application(home, dict(key=BUILTIN, name="AiOps · API locale",
                url=f"http://127.0.0.1:{port}/health/live", policy=http_policy(BUILTIN, 500)))
            for raw, in db.execute("SELECT config FROM apps"):
                config = json.loads(raw)
                self.apps[config["key"]] = Application(home, config)
                if legacy_fifo:
                    self.apps[config["key"]].planner = Planner()
            for raw, in db.execute("SELECT body FROM cases ORDER BY rowid"):
                item = json.loads(raw)
                if "inquiry" not in item:
                    item["inquiry"] = coordinate(item)
                if "investigation" not in item:
                    triage(item,advisor)
                elif "verdict" not in item["investigation"]:
                    item["investigation"].update(verdict=item["inquiry"]["verdict"],finding=finding(item["inquiry"]))
                self.incidents[item["id"]] = item
                if not item["resolved"]:
                    self.active[scope(item)] = item
                    if item["investigation"]["status"] == "pending":
                        item["investigation"]["provider"] = advisor
                        self.ready.set()
        self.forecasts = Forecasts(self.db,self.clock())
        if transport=="kafka":
            from ops92.stream import Stream
            self.stream = Stream(self)

    def investigate(self):
        """A pending case is the queue entry; no raw telemetry is copied to a broker."""
        while not self.stop.is_set():
            if not self.ready.wait(.5):
                continue
            with self.lock:
                case = next((c for c in self.active.values() if c["investigation"]["status"]=="pending"),None)
                if not case:
                    self.ready.clear()
                    continue
                snapshot = dict(case)
            report = self.metrics.advisor(prioritize(snapshot))
            with self.lock:
                if not self.stop.is_set() and self.active.get(scope(case)) is case:
                    case["investigation"] = report
                    case["advisor_at"] = self.clock()
                    try:
                        self.persist(case)
                        self.warnings.pop("investigation",None)
                    except sqlite3.Error:
                        self.warnings["investigation"] = "Rapport disponible en mémoire, enregistrement impossible."

    def review_state(self, item, now):
        """Freshness of the supporting signal, not the console heartbeat."""
        if "field" in item:
            at, limit = item["at"], 10
            if ((item["app"],item["service"],item["field"]) in self.pending_fields
                    or item["band"]!="imminent"):
                at = None
        else:
            at = self.confirmations.get(item["id"])
            limit = self.freshness(item["app"])
        valid = at is not None and 0 <= now-at <= limit and not item.get("contradicted")
        if valid and self.stream and item["app"]!="host":
            valid = not self.stream.failed and not self.stream.pending(item["app"])
        return dict(at=at,limit=limit,eligible=valid and item["proposal"]["state"]=="pending"
                    and not item.get("resolved") and not item.get("outcome"))

    def freshness(self, key):
        app = self.apps.get(key)
        return 10 if not app or app.config["url"] else 60

    def present(self, item, now):
        public = {k:v for k,v in item.items() if k not in ("evidence","diagnostic","inquiry","conversation","revision")}
        if item.get("proposal"):
            public["review"] = self.review_state(item,now)
        if "evidence" in item:
            public["detection"] = incident_summary(item)
            app = self.apps.get(item["app"])
            public["evidenceKind"] = "probe" if app and app.config["url"] else "event"
            public["provenance"] = provenance(item,public["evidenceKind"]=="probe")
            last, at, _, streak = self.streaks.get(scope(item),(0,0,None,0))
            fresh = 0<=now-last<=self.freshness(item["app"]) and 0<=now-at<=self.freshness(item["app"])
            public["healthy_streak"] = (item.get("recovery",{}).get("consecutive") if item["resolved"]
                                        else max(0,-streak) if fresh else 0)
            if not item["resolved"]:
                public["recovery_required"] = RECOVERY_COUNT
        return public

    def decide(self, uid, decision):
        with self.lock:
            now = self.clock()
            item = self.incidents.get(uid)
            if item is None:
                item = next((f for f in self.forecasts.active.values() if f["id"]==uid),None)
                if item and decision=="approved" and 0<=now-item["at"]<=10:
                    # Ingest, publication and decision share this lock. Do not
                    # transfer a decision to a replacement episode after a crossing.
                    self.update_predictions()
                    item = next((f for f in self.forecasts.active.values() if f["id"]==uid),None)
            review = item and item.get("proposal")
            if not review or review["state"] != "pending" or item.get("resolved") is not None:
                raise ValueError("Proposition indisponible ou déjà traitée.")
            if decision not in ("approved","declined"):
                raise ValueError("Décision inconnue.")
            if decision=="approved" and not self.review_state(item,now)["eligible"]:
                raise ValueError("Approbation suspendue : il manque un signal récent confirmant ce plan.")
            updated = dict(item,proposal=dict(review,state=decision,closed=now))
            if "field" in item:
                self.forecasts.save([updated])
            else:
                self.persist(updated)
            item.update(updated)
            return item["proposal"]

    def remember(self, uid, revision, reply=None):
        """Optimistic versioning prevents a late advisor from restoring erased history."""
        with self.lock:
            case = self.incidents.get(uid)
            if not case or revision is not None and revision!=case.get("revision",0):
                raise ValueError("Conversation modifiée. Rouvrez le dossier.")
            turns = []
            if reply:
                turn = {k:reply.get(k) for k in ("topic","subject","references","check","status","provider","elapsed_ms","origins")}
                # Retain section boundaries so local facts never inherit the model label.
                turn.update(at=self.clock(),text=reply.get("facts",reply["text"])[:3000])
                for field in ("steps","recovery","interpretation","verification"):
                    if reply.get(field):
                        turn[field] = reply[field]
                turns = [*case.get("conversation",[])[-7:],turn]
            updated = dict(case,conversation=turns,revision=case.get("revision",0)+1)
            self.persist(updated)
            case.update(updated)
            return turns

    def register(self, key, name, url, policy):
        if (not re.fullmatch("[a-z][a-z0-9_-]{0,39}", key) or not 1 <= len(name.strip()) <= 64
                or key in ("host", "shop", BUILTIN) or any(g["reason"] == "no_runnable_checks" for g in policy["gaps"])):
            raise ValueError("Identifiant réservé ou aucune règle exploitable.")
        config = dict(key=key, name=name.strip(), url=endpoint(url) if url else None, policy=policy)
        with self.lock:
            if len(self.apps) >= MAX_APPS or key in self.apps or any(
                    a.policy["namespace"] == policy["namespace"] for a in self.apps.values()):
                raise ValueError("Application déjà inscrite ou capacité atteinte.")
            app = Application(self.home, config)
            if self.legacy_fifo:
                app.planner = Planner()
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("INSERT INTO apps VALUES(?,?)", (key, json.dumps(config)))
            self.apps[key] = app
            self.log(key, "agent", "info", "Surveillance activée")
        return config

    def remove(self, key):
        with self.lock:
            if key == BUILTIN or key not in self.apps:
                raise ValueError("Application non modifiable.")
            if any(app == key for app, _ in self.active):
                raise ValueError("Un incident est encore ouvert pour cette application.")
            if self.stream and self.stream.pending(key):
                raise ValueError("Livraisons en attente pour cette application.")
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("DELETE FROM apps WHERE key=?", (key,))
                db.execute("DELETE FROM forecasts WHERE app=?", (key,))
                db.executemany("DELETE FROM cases WHERE id=?", [(i,) for i,c in self.incidents.items() if c["app"] == key])
            removed = self.apps.pop(key)
            for i,c in self.incidents.items():
                if c["app"]==key:
                    self.confirmations.pop(i,None)
            self.logs = deque((r for r in self.logs if r["app"] != key), maxlen=1500)
            self.incidents = {i:c for i,c in self.incidents.items() if c["app"] != key}
            self.streaks = {k:v for k,v in self.streaks.items() if k[0] != key}
            self.onsets = {k:v for k,v in self.onsets.items() if k[0] != key}
            self.forecasts.remove(key)
            self.pending_fields = {k for k in self.pending_fields if k[0]!=key}
            self.warnings.pop(key,None)
        removed.close()

    def log(self, app, service, level, message, **data):
        row = dict(id=uuid4().hex, at=self.clock(), app=app, service=service, level=level,
                   message=message, **data)
        self.logs.appendleft(row)
        return row

    def persist(self, case):
        if self.projection_db is not None:
            return self._save_case(self.projection_db,case)
        with closing(sqlite3.connect(self.db)) as db,db:
            self._save_case(db,case)

    def _save_case(self,db,case):
        db.execute("INSERT INTO cases VALUES(?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                   (case["id"], json.dumps(case, allow_nan=False)))
        if len(self.incidents) > 300:
            old = next((c["id"] for c in self.incidents.values() if c["resolved"]), None)
            if old:
                db.execute("DELETE FROM cases WHERE id=?", (old,))
                del self.incidents[old]

    def detect(self, app, service, bad, reason, report, log, limit=2, span=None, measured_at=None):
        key = identity(app,service,report.get("operation_id"))
        now = self.clock()
        at = measured_at if measured_at is not None else report.get("at",now)
        gap = self.freshness(app)
        last, previous_at, previous, streak = self.streaks.get(key,(now,at,None,0))
        if not 0<=now-at<=gap:
            bad = None
        family = signal_family(reason,report) if bad else None
        if not 0<=now-last<=gap or not 0<=at-previous_at<=gap or family!=previous:
            streak = 0
        streak = 0 if bad is None else max(0,streak)+1 if bad else min(0,streak)-1
        self.streaks[key] = now,at,family,streak
        case = self.active.get(key)
        if not case and streak==1:
            self.onsets[key] = first_signal(self.apps.get(app),service,at,now,reason,report,
                                             self.forecasts.active.values(),limit)
            if report.get("operation_id"):
                self.onsets[key].update(baseline=None,projections=[])
        elif not bad:
            self.onsets.pop(key,None)
        if not case and streak >= limit:
            case = dict(id=uuid4().hex, app=app, service=service, opened=now, resolved=None,
                        name=self.apps[app].config["name"] if app in self.apps else "Machine locale",
                         reason=reason, evidence=report, trace=log.get("trace"), authority=False)
            case["onset"] = self.onsets.pop(key,None)
            if report.get("operation_id"):
                case.update(operation=report["operation"],operation_id=report["operation_id"])
                case["confirmed_at"] = at
            if case["onset"]:
                case["onset"]["recovery_required"] = RECOVERY_COUNT
            case["inquiry"] = coordinate(case,self.apps.get(app),span,self.host)
            if report.get("queue_symptom"):
                explain_limit(case["inquiry"],service,reason,report["queue_symptom"])
            case["evidence_at"] = self.clock()
            case["diagnostic"] = analysis(case)
            triage(case,self.advisor)
            self.active[key] = self.incidents[case["id"]] = case
            self.persist(case)
            if case["investigation"]["status"]=="pending":
                self.ready.set()
        if case:
            log["incident"] = case["id"]
            # A new symptom, missing data or a healthy sample must not refresh an
            # unrelated plan. Restart starts with no positive confirmations.
            matches = bad and family==signal_family(case["reason"],case["evidence"])
            if matches and (not case.get("contradicted") or streak>=limit):
                if case.pop("contradicted",False):
                    case.pop("current_signal",None)
                    self.persist(case)
                self.confirmations[case["id"]] = at
            else:
                self.confirmations.pop(case["id"],None)
                if not matches:
                    changed = not case.get("contradicted")
                    case["contradicted"] = True
                    if bad and streak>=limit:
                        case["current_signal"] = signal_change(service,family,reason,report,at)
                        changed = True
                    if changed:
                        self.persist(case)
            if streak <= -RECOVERY_COUNT:
                case["resolved"] = now
                case.pop("current_signal",None)
                case.pop("contradicted",None)
                case["recovery"] = dict(at=at,observed=report.get("observed"),
                                        fields=report.get("latest_fields",{}),consecutive=-streak)
                expire(case,now)
                case["investigation"]["summary"] = observations(case,"why")[0]
                if case["investigation"]["status"]=="pending":
                    case["investigation"]["status"] = "local"
                del self.active[key]
                self.persist(case)
                self.log(app,service,"info","Retour à la normale confirmé",incident=case["id"])

    def ingest(self, app, event, *, probe_error=None, span=None, lock_wait=None,cursor=None):
        started = time.monotonic()
        with self.lock:
            if self.apps.get(app.key) is not app:
                raise ValueError("Application supprimée.")
            try:
                data = prepare(app.policy,event,span,lock_wait,app.learner.clock(),probe_error=probe_error)
            except ValueError as exc:
                app.errors += 1
                reason = str(exc) if re.fullmatch("[a-z_]{1,40}",str(exc)) else "invalid_measurement"
                self.log(app.key,"agent","warn","Événement refusé : "+reason)
                self.metrics.note("invalid","rejected",time.monotonic()-started,transport=self.transport)
                return app.learner.base.reject(reason)
            result = self.stream.submit(app,data,cursor) if self.stream else self.project(app,data)
            status = "duplicate" if result.get("reason")=="duplicate" else result["status"]
            self.metrics.note(data["kind"],status,time.monotonic()-started,data["received_at"]-data["at"],self.transport)
            return result

    def project(self,app,data):
        with self.lock:
            if self.apps.get(app.key) is not app or app.learner.base.ref!=data["contract"]:
                raise ValueError("scope")
            if data["kind"] in ("business","change"):
                return dict(status="unmapped",trigger=data["source_id"],authority=False)
            operation = lookup(app.policy,data)
            now = app.learner.clock()
            while app.identities and next(iter(app.identities.values()))[0]<=now-60:
                del app.identities[next(iter(app.identities))]
            previous = app.identities.get(data["source_id"])
            if previous and previous[1]!=data["digest"]:
                app.errors += 1
                return app.learner.base.reject("id_conflict")
            event = as_record(data)
            span,lock_wait,probe_error = data["span"],data["lock_wait"],data["probe_error"]
            window = None
            if isinstance(event,dict) and "queue_window" in event:
                event = dict(event)
                try:
                    window = pressure(app.policy,event,event.pop("queue_window"),self.clock())
                except (KeyError,ValueError,TypeError,OverflowError,StopIteration):
                    app.errors += 1
                    return app.learner.base.reject("queue_window")
            result = app.learner.ingest(event)
            app.closed(result["closed"])
            cold = result["cold"]
            if cold["status"] == "rejected":
                app.errors += 1
                self.log(app.key,"agent","warn","Événement refusé : "+cold["reason"])
                return cold
            safe = next(reversed(app.learner.base.events.values()))
            app.identities[data["source_id"]] = now,data["digest"]
            if len(app.identities)>app.policy["defaults"]["max_events"]:
                del app.identities[next(iter(app.identities))]
            fields, service = safe["fields"], safe["service"]
            if window:
                app.planner.update(service,window)
            elif "queue_depth" in fields or "oldest_age_s" in fields:
                app.planner.invalidate(service,safe["at"])
            measured = diagnose(app.policy, event, cold, lock_wait)
            if span:
                rule = app.learner.base.rules.get((service,"timeout"))
                timeout = None
                if rule:
                    timeout = dict(threshold=rule["threshold"],comparator=rule["breach"],documents=rule["refs"],
                                   breach=fields["duration_ms"]>=rule["threshold"])
                span = dict(span,excluded=bool(data["exclude"]),start=safe["at"]-fields["duration_ms"]/1000,duration=fields["duration_ms"],
                            event=cold["trigger"],database=measured,timeout=timeout)
                app.graph.add(span, self.clock())
            status = fields.get("status")
            failed = bool(probe_error or status is not None and status >= (400 if app.config["url"] else 500))
            if not self.legacy_fifo and not failed and ("queue_depth" in fields or "oldest_age_s" in fields):
                cold = queue_report(app.policy,safe,cold)
            trigger = cold["status"] in ("symptom","suspected","conflicting")
            # A correlated log or unrelated gauge can explain a previous breach,
            # but it is not another measurement of that breach.
            current = [v for v in cold["evidence"].values() if v["service"] == service
                       and FIELDS[v["metric"]] in fields and v["last"] == safe["at"]]
            breaches = [v for v in current if v["breach"]]
            relevant = any(FIELDS[metric] in fields for owner,metric in app.learner.base.rules if owner==service)
            direct = failed or bool(safe["code"] or app.config["url"]) or relevant or status is not None
            bad = failed or (trigger and bool(breaches or safe["code"]))
            reason = probe_error or (f"HTTP {status}" if failed else None)
            if not reason and bad:
                mechanism = cold["possible_mechanism"] if cold["location"]==service else None
                reason = mechanism or safe["code"] or cold.get("queue_metric") or next(
                    (v["metric"] for v in breaches), "Signal contradictoire")
            fresh = (status is not None and "duration_ms" in fields if app.config["url"] else
                     direct and bool(fields) and cold["status"] == "within_observed_limits")
            if not self.legacy_fifo and (app.key,service) in self.active:
                required = set(app.policy["required"].get(service,())) & {"queue_depth","oldest_age_s"}
                if required and not required<=fields.keys():
                    fresh = False
            state = "error" if bad else "ok" if fresh else "partial"
            public_fields = {k:v for k,v in fields.items() if not (probe_error and k=="status")}
            point = dict(at=safe["at"], service=service, fields=public_fields, state=state, **public_fields)
            if data["exclude"]:
                point["excluded"] = True
            if operation:
                point["operation"] = operation
            elif app.policy["endpoints"] and status is not None:
                point["operation"] = None
            if app.config["url"]:
                point.update(probe_error=probe_error,contract_status=status,
                             probe_failed=failed if status is not None or probe_error else None)
            if direct or service not in app.last or app.last[service]["state"] == "partial":
                app.last[service] = point
            app.samples.append(point)
            self.pending_fields.update((app.key,service,k) for k in fields)
            message = probe_error or safe["code"] or template(event.get("message", ""))
            if app.config["url"]:
                message = probe_error or f"GET · HTTP {status}"
            log = self.log(app.key,service,"error" if bad else "info" if fresh or not direct else "warn",
                             message or reason or "Mesure reçue", fields=public_fields,
                             trace=safe["trace"][:12] if safe["trace"] else None, event=cold["trigger"])
            if "operation" in point:
                log["operation"] = point["operation"]
            if not direct and not operation:
                return cold
            snapshot = dict(cold, latest_fields=fields)
            if measured:
                snapshot["database"] = measured
                ref = measured["document"]
                snapshot["citations"] = {**cold["citations"], ref:app.policy["references"][ref]}
            if bad:
                topology = app.graph.snapshot(app.policy, self.clock())
                snapshot["observed_links"] = [edge for edge in topology["links"]
                                               if service in (edge["source"], edge["target"])]
            if operation and data["exclude"]:
                return cold
            if operation:
                observe(self,app,data,operation,snapshot,log,span)
                if not direct:
                    return cold
                # Do not open a second service case for the same individual
                # HTTP error. Aggregate and resource checks remain independent.
                other = [v for v in breaches if v["metric"]!="timeout"]
                if failed or reason=="timeout":
                    if not other:
                        self.detect(app.key,service,None,None,snapshot,{},measured_at=safe["at"])
                        return cold
                    reason = other[0]["metric"]
                    log = dict(log)
            # A real 5xx may also be the first breached rolling window. Keep
            # this second observation separate from a streak of failed requests.
            prior = app.rate_onsets.pop(service,None)
            if app.config["url"] and any(v["metric"]=="error_rate" for v in breaches):
                key = app.key,service
                if reason=="error_rate" and prior and key not in self.active:
                    self.streaks[key] = prior["received"],prior["at"],"error_rate",1
                    self.onsets[key] = prior
                elif failed and key not in self.active and 0<=self.clock()-safe["at"]<=10:
                    app.rate_onsets[service] = first_signal(app,service,safe["at"],self.clock(),
                                                            "error_rate",snapshot,[],2)
            self.detect(app.key,service,True if bad else False if fresh else None, reason, snapshot, log,
                        span=span,measured_at=safe["at"])
            return cold

    def sample_host(self):
        with self.lock:
            point = self.host.sample()
            self.pending_fields.update(("host","machine",field) for field in DEFAULTS)
            for field, limit in DEFAULTS.items():
                value = point[field]
                if value is not None and (value >= limit or ("host",field) in self.active):
                    line = self.log("host",field,"warn" if value >= limit else "info",f"{field.upper()} · {value} %")
                    self.detect("host", field, value >= limit, f"{field.upper()} ≥ {limit} %",
                                dict(observed=value, threshold=limit, at=point["at"]), line, 3)
                else:
                    self.detect("host",field,None if value is None else False,None,dict(at=point["at"]),{},3)
            return list(self.apps.values())

    def sample_app(self, app):
        if app.config["url"]:
            with app.transport:
                if self.apps.get(app.key) is not app:
                    return
                if app.client is None:
                    app.client = httpx.Client(trust_env=False, follow_redirects=False, timeout=1.5)
                status, duration, error = probe(app.config["url"], app.client)
            self.ingest(app, dict(namespace=app.policy["namespace"], service="http", version="v1",
                        id=uuid4().hex, at=self.clock(), status=status, duration_ms=duration), probe_error=error)
        else:
            for record in app.inbox.read():
                self.ingest(app, record)
        with self.lock:
            app.closed(app.learner.close())

    def update_predictions(self):
        def streams():
            for field, limit in DEFAULTS.items():
                yield "host","machine",self.host.samples,field,limit
            for app in self.apps.values():
                for rule in app.policy["checks"]:
                    if rule["minimum"] == 1:
                        points = (s for s in app.samples if s["service"] == rule["service"])
                        yield app.key,rule["service"],points,rule["field"],rule["threshold"],rule["breach"]
        with self.lock:
            self.forecasts.update(streams(),self.clock())
            self.pending_fields.clear()

    def run(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            while not self.stop.is_set():
                start = time.monotonic()
                try:
                    apps = self.sample_host()
                    jobs = [(a,pool.submit(self.sample_app,a)) for a in apps]
                    for app,job in jobs:
                        try:
                            job.result()
                            self.warnings.pop(app.key,None)
                        except (OSError, ValueError, TypeError, sqlite3.Error, KeyError, OverflowError):
                            self.warnings[app.key] = "Collecte interrompue"
                    with self.lock:
                        self.update_predictions()
                        self.warnings.pop("host",None)
                except Exception:
                    self.warnings["host"] = "Mesures locales indisponibles"
                self.stop.wait(max(.2, 2-(time.monotonic()-start)))
        for app in list(self.apps.values()):
            app.close()

    def snapshot(self):
        with self.lock:
            now = self.clock()
            affected = {(c["app"],c["service"]) for c in self.active.values() if c.get("operation_id")}
            apps = [a.describe(now) for a in self.apps.values()]
            for item in apps:
                for service in item["services"]:
                    if (item["key"],service["name"]) in affected and service["status"]!="stale":
                        service["status"] = "error"
            return dict(at=now, started=self.started, host=self.host.info, points=list(self.host.samples),
                        transport=self.transport,delivery=self.stream.box.status() if self.stream else None,
                         processes=self.host.processes, warnings=dict(self.warnings), advisor=self.advisor,
                         forecasts=[self.present(f,now) for f in self.forecasts.active.values()],
                         outlooks=self.forecasts.outlooks,
                         baselines=[dict(app=a.key,service=service,**summary)
                                    for a in self.apps.values() for service in a.policy["required"]
                                    if (summary:=baseline(a,service,now))],
                         forecast_history=list(self.forecasts.history),
                         reserve_estimates=[dict(v,app=a.key) for a in self.apps.values()
                            for v in a.planner.visible(now) if (a.key,v["service"]) not in self.active],
                        apps=apps,
                         incidents=[self.present(item,now) for item in reversed(self.incidents.values())],
                        logs=list(self.logs)[:300], authority=False)
