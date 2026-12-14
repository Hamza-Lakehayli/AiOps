"""Local learning journal: one policy, bounded history and explicit human decisions."""

from contextlib import contextmanager, closing
import json
import sqlite3
import time

from ops84.extract import fingerprint
from .baseline import MAX_HISTORY, compare, features

PENDING = 128
MAX_CASES = 256
UNDO = 8
CAUSES = ("pool_pressure", "cpu_pressure", "backlog", "demand_surge", "worker_slowdown",
          "dependency_latency", "storage_contention", "deployment_regression", "network_delay", "other")
ACTIONS = ("none", "restart", "rollback", "scale", "configuration", "code_fix", "other")
OUTCOMES = ("unverified", "recovered", "unchanged", "worse")
SCHEMA = """
CREATE TABLE IF NOT EXISTS identity(contract TEXT PRIMARY KEY, revision INTEGER NOT NULL, clock REAL NOT NULL);
CREATE TABLE IF NOT EXISTS watermarks(service TEXT PRIMARY KEY, end INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS windows(
    ref TEXT PRIMARY KEY, bucket TEXT NOT NULL, end INTEGER NOT NULL, body TEXT NOT NULL,
    phase TEXT NOT NULL, revision INTEGER, reviewed REAL
);
CREATE INDEX IF NOT EXISTS by_bucket ON windows(bucket,phase,end);
CREATE TABLE IF NOT EXISTS feedback(
    ref TEXT PRIMARY KEY, incident TEXT UNIQUE NOT NULL, feature TEXT NOT NULL, proposal TEXT NOT NULL,
    cause TEXT, action TEXT, outcome TEXT, revision INTEGER, reviewed REAL
);
"""


class Journal:
    def __init__(self, home, contract, clock=time.time):
        self.clock = clock
        self.contract = contract
        home.mkdir(parents=True, exist_ok=True)
        self.path = home/"learning-v85.sqlite"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO identity SELECT ?,0,0 WHERE NOT EXISTS(SELECT 1 FROM identity)", (contract,))
            if db.execute("SELECT contract FROM identity").fetchall() != [(contract,)]:
                raise ValueError("Learning workspace belongs to another contract")

    @contextmanager
    def transaction(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            row = db.execute("SELECT * FROM identity").fetchone()
            if not row or row["contract"] != self.contract:
                raise ValueError("Wrong learning contract")
            now = self.clock()
            if write:
                if now < row["clock"]:
                    raise ValueError("Clock reversal")
                db.execute("UPDATE identity SET clock=?", (now,))
            yield db, row["revision"], now

    def _history(self, db, window, cutoff=None):
        rows = db.execute("""SELECT body FROM windows WHERE bucket=? AND phase='healthy'
            AND end<=? AND reviewed<=? ORDER BY end DESC LIMIT ?""",
            (window["group"], window["start"], window["start"] if cutoff is None else cutoff, MAX_HISTORY))
        return [json.loads(r["body"])["window"] for r in rows]

    def record(self, window):
        with self.transaction(True) as (db, revision, now):
            last = db.execute("SELECT end FROM watermarks WHERE service=?", (window["service"],)).fetchone()
            if window["end"] > now or last and last["end"] > window["start"]:
                raise ValueError("Window is incomplete or already closed")
            db.execute("INSERT OR REPLACE INTO watermarks VALUES(?,?)", (window["service"], window["end"]))
            evaluation = compare(window, self._history(db, window))
            signature = features(window, evaluation)
            labels = db.execute("""SELECT cause,count(*) AS votes FROM feedback WHERE feature=?
                AND cause IS NOT NULL AND reviewed<=? GROUP BY cause ORDER BY votes DESC,cause""",
                (signature, window["start"])).fetchall()
            support = sum(r["votes"] for r in labels)
            suggestion = None
            signal = evaluation["advisory"] or window["breaches"] or window["signatures"] or "error" in window["exclusions"]
            if signal and support >= 3 and labels[0]["votes"]/support >= .8:
                suggestion = labels[0]["cause"]
            eligible = not window["exclusions"] and not evaluation["advisory"]
            phase = "pending" if eligible else "excluded"
            body = dict(window=window, comparison=evaluation, revision=revision,
                        shadow=dict(cause=suggestion, confirmed_cases=support, authority=False))
            ref = fingerprint([self.contract, body])
            # Never retain simulated or maintenance summaries for later approval.
            if not set(window["exclusions"]).intersection({"synthetic", "maintenance", "deployment"}):
                db.execute("INSERT INTO windows VALUES(?,?,?,?,?,NULL,NULL)",
                           (ref, window["group"], window["end"], json.dumps(body, allow_nan=False), phase))
                db.execute("""DELETE FROM windows WHERE ref IN (SELECT ref FROM windows
                    WHERE phase!='healthy' ORDER BY end DESC,rowid DESC LIMIT -1 OFFSET ?)""", (PENDING,))
            return dict(**body, ref=ref, phase=phase, authority=False)

    def review(self, ref, decision, *, incident=None, proposal=None):
        with self.transaction(True) as (db, revision, now):
            row = db.execute("SELECT * FROM windows WHERE ref=?", (ref,)).fetchone()
            if not row or row["phase"] not in ("pending", "excluded"):
                raise ValueError("Unknown or reviewed window")
            body = json.loads(row["body"])
            if fingerprint([self.contract, body]) != ref:
                raise ValueError("Changed review summary")
            window = body["window"]
            if decision == "healthy":
                # A summary can have been collected before another review established a baseline.
                current = compare(window, self._history(db, window, now))
                if (row["phase"] != "pending" or window["exclusions"] or body["comparison"]["advisory"]
                        or current["advisory"] or now < window["end"]):
                    raise ValueError("Window is not eligible for healthy learning")
                revision += 1
                db.execute("UPDATE identity SET revision=?", (revision,))
            elif decision == "incident":
                if (not isinstance(incident, str) or not incident.strip() or len(incident) > 256
                        or proposal not in CAUSES or set(window["exclusions"])-{"error", "incident", "breach"}):
                    raise ValueError("Invalid or incomplete incident")
                if db.execute("SELECT count(*) FROM feedback").fetchone()[0] >= MAX_CASES:
                    raise ValueError("Feedback capacity reached; export or remove records")
                db.execute("INSERT INTO feedback(ref,incident,feature,proposal) VALUES(?,?,?,?)",
                           (ref, fingerprint([self.contract, incident.strip()]), features(window, body["comparison"]), proposal))
            elif decision != "reject":
                raise ValueError("Invalid review")
            db.execute("UPDATE windows SET phase=?,revision=?,reviewed=? WHERE ref=?",
                       (decision, revision if decision == "healthy" else None, now, ref))
            db.execute("""DELETE FROM windows WHERE ref IN (SELECT ref FROM windows
                WHERE bucket=? AND phase='healthy' ORDER BY end DESC LIMIT -1 OFFSET ?)""",
                       (row["bucket"], MAX_HISTORY+UNDO))
            return revision

    def confirm(self, ref, cause, action="none", outcome="unverified"):
        if cause not in CAUSES or action not in ACTIONS or outcome not in OUTCOMES:
            raise ValueError("Unknown verified label")
        with self.transaction(True) as (db, revision, now):
            changed = db.execute("""UPDATE feedback SET cause=?,action=?,outcome=?,revision=?,reviewed=?
                WHERE ref=? AND cause IS NULL""", (cause, action, outcome, revision+1, now, ref))
            if changed.rowcount != 1:
                raise ValueError("Expected an unconfirmed proposal")
            db.execute("UPDATE identity SET revision=revision+1")
            return revision+1

    def rollback(self, expected):
        with self.transaction(True) as (db, revision, _):
            if revision != expected or revision == 0:
                raise ValueError("Stale revision")
            # Undo only the current model change, never automatically reactivate labels.
            removed = db.execute("DELETE FROM windows WHERE phase='healthy' AND revision=?", (revision,)).rowcount
            removed += db.execute("DELETE FROM feedback WHERE revision=?", (revision,)).rowcount
            if removed != 1:
                raise ValueError("No reversible change at this revision")
            db.execute("UPDATE identity SET revision=revision+1")
            return revision+1

    def forget(self, ref):
        with self.transaction(True) as (db, revision, _):
            removed = db.execute("DELETE FROM windows WHERE ref=?", (ref,)).rowcount
            removed += db.execute("DELETE FROM feedback WHERE ref=?", (ref,)).rowcount
            if not removed:
                raise ValueError("Unknown reference")
            db.execute("UPDATE identity SET revision=revision+1")
            return revision+1

    def reset(self, expected):
        with self.transaction(True) as (db, revision, _):
            if expected != self.contract:
                raise ValueError("Wrong reset confirmation")
            db.execute("DELETE FROM windows")
            db.execute("DELETE FROM feedback")
            db.execute("DELETE FROM watermarks")
            db.execute("UPDATE identity SET revision=revision+1")
            return revision+1

    def inspect(self, export=False):
        with self.transaction() as (db, revision, _):
            result = dict(contract=self.contract, revision=revision, authority=False,
                          counts=dict(db.execute("SELECT phase,count(*) FROM windows GROUP BY phase")),
                          feedback=[dict(r) for r in db.execute("SELECT * FROM feedback ORDER BY rowid")])
            if export:
                result["windows"] = [dict(ref=r["ref"], phase=r["phase"], reviewed=r["reviewed"],
                                          learned_revision=r["revision"], **json.loads(r["body"]))
                                     for r in db.execute("SELECT * FROM windows ORDER BY rowid")]
            else:
                result["review_queue"] = [dict(r) for r in db.execute("""SELECT ref,bucket,end,phase FROM windows
                    WHERE phase IN ('pending','excluded') ORDER BY end DESC LIMIT 128""")]
            return result
