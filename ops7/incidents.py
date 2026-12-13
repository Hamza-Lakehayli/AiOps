"""One open case per scoped journey and family, with immutable transition evidence."""

import hashlib
import json

from . import notify, store
from .identity import authorize

SERVICES = {"fulfilment_delay":"fulfilment", "checkout_errors":"gateway", "checkout_latency":"gateway"}
DEPENDENCIES = {"gateway":{"orders","payments"}, "fulfilment":{"orders"}}
SCHEMA = notify.SCHEMA + """
CREATE TABLE IF NOT EXISTS incidents(
    id TEXT PRIMARY KEY, scope TEXT, journey TEXT, family TEXT, service TEXT, owner TEXT,
    severity TEXT, state TEXT, revision INTEGER, opened REAL, last_page REAL, updated REAL,
    evidence TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS active_case ON incidents(scope,journey,family) WHERE state!='resolved';
CREATE TABLE IF NOT EXISTS incident_history(
    seq INTEGER PRIMARY KEY, incident TEXT REFERENCES incidents(id), revision INTEGER,
    at REAL, actor TEXT, transition TEXT, snapshot TEXT, request_id TEXT, intent TEXT,
    UNIQUE(incident,revision), UNIQUE(incident,actor,request_id)
);
CREATE TABLE IF NOT EXISTS processed_ticks(
    scope TEXT, journey TEXT, family TEXT, tick INTEGER, PRIMARY KEY(scope,journey,family)
);
"""


def initialize(path):
    store.initialize(path)
    with store.connect(path) as db:
        db.executescript(SCHEMA)


def related(service, trace, symptom):
    return (symptom["service"] in DEPENDENCIES.get(service, set())
            or bool(trace and symptom.get("trace") == trace))


def _save(db, row, actor, action, request_id=None, intent=None):
    db.execute("""INSERT INTO incidents VALUES(:id,:scope,:journey,:family,:service,:owner,:severity,
               :state,:revision,:opened,:last_page,:updated,:evidence)
               ON CONFLICT(id) DO UPDATE SET owner=excluded.owner, severity=excluded.severity,
               state=excluded.state,revision=excluded.revision,last_page=excluded.last_page,
               updated=excluded.updated,evidence=excluded.evidence""",row)
    db.execute("""INSERT INTO incident_history(incident,revision,at,actor,transition,snapshot,request_id,intent)
               VALUES (?,?,?,?,?,?,?,?)""",
               (row["id"],row["revision"],row["updated"],actor,action,json.dumps(row),request_id,intent))


def reduce_incident(db, scope, journey, decision, published, *, symptoms=()):
    """Caller owns the transaction, including the consumer's durable evaluation cursor."""
    family, tick = decision["family"],decision["tick"]
    service = SERVICES[family]
    if tick > published:
        raise ValueError("Cannot publish a future decision")
    moved = db.execute("""INSERT INTO processed_ticks VALUES(?,?,?,?) ON CONFLICT(scope,journey,family)
                          DO UPDATE SET tick=excluded.tick WHERE tick<excluded.tick""",
                       (scope,journey,family,tick))
    if not moved.rowcount:
        return None
    current = db.execute("""SELECT * FROM incidents WHERE scope=? AND journey=? AND family=?
                         AND state!='resolved'""",(scope,journey,family)).fetchone()
    state = decision["state"]
    if not current and state != "confirmed":
        return None
    priority = "medium" if family == "checkout_latency" else "high"
    if current:
        row = dict(current)
        if state == "recovered":
            action = "recovered"
            row["state"] = "resolved"
        elif state == "confirmed" and row["state"]=="open" and published-row["last_page"] >= 900:
            action = "reminder"
        else:
            return None
        row["revision"] += 1
        row["updated"] = published
    else:
        uid = hashlib.sha256(store.encode([scope,journey,family,decision["onset"]])).hexdigest()
        row = dict(id=uid,scope=scope,journey=journey,family=family,service=service,owner="on-call",
                   severity=priority,state="open",revision=1,opened=published,last_page=published,updated=published)
        action = "initial"
    evidence = {"decision":decision,"links":[s["id"] for s in symptoms if s["scope"] == scope
                and related(service, decision.get("trace"), s)]}
    row["evidence"] = json.dumps(evidence)
    if action in ("initial","reminder") and notify.route(db,row,action,published):
        row["last_page"] = published
    _save(db,row,"detector",action)
    return row


def transition(path, actor, incident_id, revision, request_id, state, now):
    intent = json.dumps([revision,state])
    with store.connect(path,write=True) as db:
        result = db.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
        if not result or not authorize(actor,"transition",result["service"],result["scope"]):
            raise store.Refusal(404,"Incident not found")
        old = db.execute("SELECT intent,snapshot FROM incident_history WHERE incident=? AND actor=? AND request_id=?",
                         (incident_id,actor.name,request_id)).fetchone()
        if old:
            if old["intent"] != intent:
                raise store.Refusal(409,"Idempotency conflict")
            return json.loads(old["snapshot"])
        row = dict(result)
        allowed = {"open":"acknowledged","acknowledged":"investigating","investigating":"monitoring"}
        if row["revision"] != revision or not state or state != allowed.get(row["state"]):
            raise store.Refusal(409,"Obsolete revision or incorrect transition")
        row.update(revision=revision+1,state=state,owner=actor.name,updated=now)
        _save(db,row,actor.name,state,request_id,intent)
        return row
