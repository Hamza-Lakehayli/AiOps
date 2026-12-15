"""Point-in-time facts, independent of the live window and any replay."""

from contextlib import closing
import json
import math
import sqlite3

from ops86.monitor import Monitor


RETENTION = 30*86400
LIMIT = 10000
SCHEMA = """
CREATE TABLE IF NOT EXISTS history(
    seq INTEGER PRIMARY KEY, app TEXT NOT NULL, contract TEXT NOT NULL,
    uid TEXT NOT NULL, available REAL NOT NULL, body TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS history_case ON history(app,contract,uid,available,seq);
CREATE INDEX IF NOT EXISTS history_time ON history(app,available,seq);
CREATE TABLE IF NOT EXISTS history_gaps(
    app TEXT PRIMARY KEY, first_lost REAL NOT NULL);
CREATE TRIGGER IF NOT EXISTS forget_history AFTER DELETE ON apps BEGIN
    DELETE FROM history WHERE app=OLD.key;
    DELETE FROM history_gaps WHERE app=OLD.key;
END;
"""


def facts(app,case):
    """Copy only factual fields. Never snapshot the mutable case wholesale."""
    report = case["evidence"]
    measurements = [{k:point[k] for k in ("service","metric","observed","threshold","comparator",
                                           "count","first","last","breach","documents")}
                    for point in report.get("evidence",{}).values()]
    return dict(id=case["id"],service=case["service"],version=app.policy["nodes"][case["service"]]["version"],
                opened=case["opened"],resolved=case["resolved"],reason=case["reason"],
                contradicted=bool(case.get("contradicted")),review=(case.get("proposal") or {}).get("state"),
                trigger=report.get("trigger"),citations=sorted(report.get("citations",{})),
                measurements=measurements,fields=report.get("latest_fields",{}),
                recovery_at=case.get("recovery",{}).get("at"),authority=False,
                **{k:case[k] for k in ("operation","operation_id","followup","verification","review_revision") if k in case})


def prune(db,key,now):
    # Remove a prefix only. Keep a conservative gap marker even after the
    # original live case has been evicted from the short console window.
    boundary = db.execute("""SELECT available,seq FROM history WHERE app=?
                             ORDER BY available DESC,seq DESC LIMIT 1 OFFSET ?""",(key,LIMIT)).fetchone()
    first = db.execute("SELECT min(available) FROM history WHERE app=?",(key,)).fetchone()[0]
    if first is None or (first>=now-RETENTION and not boundary):
        return
    db.execute("""INSERT INTO history_gaps VALUES(?,?) ON CONFLICT(app) DO UPDATE
                  SET first_lost=min(first_lost,excluded.first_lost)""",(key,first))
    db.execute("DELETE FROM history WHERE app=? AND available<?",(key,now-RETENTION))
    if boundary:
        db.execute("DELETE FROM history WHERE app=? AND (available,seq)<=(?,?)",(key,*boundary))


def append(db,key,contract,uid,now,snapshot):
    body = json.dumps(snapshot,sort_keys=True,allow_nan=False,separators=(",",":"))
    last = db.execute("""SELECT body FROM history WHERE app=? AND contract=? AND uid=?
                         ORDER BY available DESC,seq DESC LIMIT 1""",(key,contract,uid)).fetchone()
    if last and last[0]==body:
        return
    db.execute("INSERT INTO history(app,contract,uid,available,body) VALUES(?,?,?,?,?)",
               (key,contract,uid,now,body))
    prune(db,key,now)


def read(db,key,contract,until,now,uid=None):
    if not math.isfinite(until) or not 0<=until<=now:
        raise ValueError("Invalid cutoff")
    params = [key,contract,now-RETENTION,until]
    where = "app=? AND contract=? AND available>=? AND available<=?"
    if uid is not None:
        where += " AND uid=?"
        params.append(uid)
    rows = db.execute(f"""
        SELECT available,body FROM (
            SELECT available,body,seq,row_number() OVER (
                PARTITION BY uid ORDER BY available DESC,seq DESC) AS rank
            FROM history WHERE {where}
        ) WHERE rank=1 ORDER BY available DESC,seq DESC LIMIT 101""",params).fetchall()
    lost = db.execute("""SELECT 1 FROM history_gaps WHERE app=? AND first_lost<=?
                         UNION ALL SELECT 1 FROM history WHERE app=? AND available<? AND available<=?
                         LIMIT 1""",(key,until,key,now-RETENTION,until)).fetchone()
    return dict(historical=True,authority=False,until=until,contract=contract,
                truncated=bool(lost) or len(rows)>100,missing=not rows,
                cases=[dict(json.loads(body),available=at) for at,body in rows[:100]])


class HistoryMonitor(Monitor):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        with closing(sqlite3.connect(self.db)) as db,db:
            db.executescript(SCHEMA)
        self._cleanup()

    def _cleanup(self):
        now = self.clock()
        with self.lock,closing(sqlite3.connect(self.db)) as db,db:
            for key in self.apps:
                prune(db,key,now)
        self.next_cleanup = now+3600

    def sample_host(self):
        if self.clock()>=self.next_cleanup:
            self._cleanup()
        return super().sample_host()

    def _save_case(self,db,case):
        super()._save_case(db,case)
        app = self.apps.get(case["app"])
        if not app or case["evidence"].get("contract")!=app.learner.base.ref:
            return
        append(db,app.key,app.learner.base.ref,case["id"],self.clock(),facts(app,case))

    def history(self,key,until=None,uid=None):
        with self.lock,closing(sqlite3.connect(self.db)) as db:
            app = self.apps[key]
            now = self.clock()
            return read(db,key,app.learner.base.ref,now if until is None else until,now,uid)
