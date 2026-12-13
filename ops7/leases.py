"""Durable, single-queue permits. SQLite serializes claims, approvals and stops."""

import json
import uuid

from . import audit,store
from .policy import authorize, TARGET, DELAY, LIFETIME, LIMIT, SPACING

SCHEMA = audit.SCHEMA + """
CREATE TABLE IF NOT EXISTS controls(
    id INTEGER PRIMARY KEY CHECK(id=1), disabled INTEGER, epoch INTEGER, last_time REAL
);
INSERT OR IGNORE INTO controls VALUES(1,0,0,0);
CREATE TABLE IF NOT EXISTS actions(
    id TEXT PRIMARY KEY, target TEXT, forecast INTEGER, incident TEXT, revision INTEGER, policy TEXT,
    requester TEXT, request_id TEXT, created REAL, state TEXT, reviewer TEXT, approved REAL, due REAL,
    permit TEXT UNIQUE, epoch INTEGER UNIQUE, started REAL, expires REAL, released REAL, reason TEXT,
    UNIQUE(target,forecast), UNIQUE(requester,request_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_lease ON actions(target)
    WHERE state IN ('scheduled','active');
"""


def initialize(path):
    with store.connect(path) as db:
        db.executescript(SCHEMA)


def _refuse(reason):
    raise store.Refusal(409,reason)


def _guard(db,now):
    audit.verify(db)
    control = db.execute("SELECT * FROM controls WHERE id=1").fetchone()
    if control["disabled"] or now<control["last_time"]:
        _refuse("disabled_or_clock_reversal")
    db.execute("UPDATE controls SET last_time=? WHERE id=1",(now,))
    return control


def get(db,uid):
    row = db.execute("SELECT * FROM actions WHERE id=?",(uid,)).fetchone()
    if not row:
        raise store.Refusal(404,"Unknown action")
    return dict(row)


def _record(db,uid,now,actor,event,reason=None):
    row = get(db,uid)
    audit.append(db,now,actor,event,row,reason)
    return row


def _fresh(db,gate,snapshot,action,now,ready,mode):
    if action["policy"]!=gate.digest or action["forecast"]!=(snapshot.get("forecast") or {}).get("tick"):
        _refuse("obsolete_forecast")
    current = db.execute("SELECT revision,state FROM incidents WHERE id=?",(action["incident"],)).fetchone()
    if not current or current["revision"]!=action["revision"] or current["state"]=="resolved":
        _refuse("obsolete_incident")
    reason = authorize(gate,TARGET,mode,snapshot,now,approved=True,ready=ready)
    if reason:
        _refuse(reason)


def request(db,gate,snapshot,incident,revision,actor,request_id,now,ready,mode):
    _guard(db,now)
    old = db.execute("SELECT * FROM actions WHERE requester=? AND request_id=?",(actor,request_id)).fetchone()
    if old:
        if (old["incident"],old["revision"])!=(incident,revision):
            _refuse("request_conflict")
        return dict(old)
    forecast = (snapshot.get("forecast") or {}).get("tick")
    _fresh(db,gate,snapshot,dict(policy=gate.digest,forecast=forecast,incident=incident,revision=revision),
           now,ready,mode)
    uid = uuid.uuid4().hex
    if db.execute("SELECT 1 FROM actions WHERE target=? AND forecast=?",(TARGET,forecast)).fetchone():
        _refuse("already_requested")
    db.execute("""INSERT INTO actions(id,target,forecast,incident,revision,policy,requester,request_id,created,state)
               VALUES(?,?,?,?,?,?,?,?,?,'requested')""",
               (uid,TARGET,forecast,incident,revision,gate.digest,actor,request_id,now))
    return _record(db,uid,now,actor,"requested")


def _budget(db,at):
    starts = db.execute("SELECT COUNT(*),MAX(started) FROM actions WHERE target=? AND started>?",
                        (TARGET,at-3600)).fetchone()
    if starts[0]>=LIMIT or (starts[1] is not None and at-starts[1]<SPACING):
        _refuse("budget")


def issue(db,gate,snapshot,uid,reviewer,now,ready,mode):
    control = _guard(db,now)
    action = get(db,uid)
    if action["state"]!="requested" or now>=action["created"]+45:
        _refuse("expired_request")
    if reviewer==action["requester"]:
        _refuse("independent_approval_required")
    _fresh(db,gate,snapshot,action,now,ready,mode)
    if db.execute("SELECT 1 FROM actions WHERE state IN ('scheduled','active')").fetchone():
        _refuse("busy")
    _budget(db,now+DELAY)
    epoch = control["epoch"]+1
    db.execute("UPDATE controls SET epoch=? WHERE id=1",(epoch,))
    db.execute("""UPDATE actions SET reviewer=?,approved=?,due=?,permit=?,epoch=?,state='scheduled'
                  WHERE id=?""",(reviewer,now,now+DELAY,uuid.uuid4().hex,epoch,uid))
    return _record(db,uid,now,reviewer,"scheduled")


def approve(db,gate,snapshot,uid,reviewer,now,ready,mode):
    return issue(db,gate,snapshot,uid,reviewer,now,ready,mode)


def claim(db,gate,snapshot,now,mode):
    control = _guard(db,now)
    row = db.execute("SELECT * FROM actions WHERE state='scheduled' AND due<=?",(now,)).fetchone()
    if not row:
        return None
    if row["epoch"]!=control["epoch"] or now>=row["approved"]+45:
        _refuse("expired_permit")
    _fresh(db,gate,snapshot,row,now,True,mode)
    _budget(db,now)
    db.execute("UPDATE actions SET state='active',started=?,expires=? WHERE id=?",
               (now,now+LIFETIME,row["id"]))
    return _record(db,row["id"],now,"standby","activated")


def revoke(db,uid,actor,now,reason):
    action = get(db,uid)
    if action["state"] not in ("requested","scheduled","active"):
        return action
    when = min(now,action["expires"]) if action["expires"] else now
    db.execute("UPDATE actions SET state='closed',released=?,reason=? WHERE id=?",(when,reason,uid))
    return _record(db,uid,now,actor,"released",reason)


def reconcile(db,now,*,restart=False):
    active = db.execute("SELECT * FROM actions WHERE state!='closed'").fetchall()
    for row in active:
        deadline = row["expires"] or (row["approved"] or row["created"])+45
        if restart or now>=deadline:
            revoke(db,row["id"],"controller",now,"restart" if restart else "expired")


def disable(db,actor,now):
    db.execute("UPDATE controls SET disabled=1 WHERE id=1")
    for row in db.execute("SELECT id FROM actions WHERE state!='closed'").fetchall():
        revoke(db,row["id"],actor,now,"disabled")
    audit.append(db,now,actor,"disabled")
