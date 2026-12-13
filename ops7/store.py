"""Transactional intake and delivery state. One event identity survives all retries."""

from contextlib import closing, contextmanager
from hashlib import sha256
import json
import sqlite3
from uuid import uuid4

SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox(
    seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, source TEXT NOT NULL, event_id TEXT NOT NULL,
    service TEXT NOT NULL, received REAL NOT NULL, payload BLOB NOT NULL, delivered REAL,
    UNIQUE(scope,source,event_id)
);
CREATE INDEX IF NOT EXISTS pending ON outbox(seq) WHERE delivered IS NULL;
CREATE TABLE IF NOT EXISTS quarantine(id INTEGER PRIMARY KEY, digest TEXT, reason TEXT, at REAL);
CREATE TABLE IF NOT EXISTS admissions(source TEXT, at REAL);
CREATE INDEX IF NOT EXISTS recent ON admissions(source,at);
CREATE TABLE IF NOT EXISTS projection(
    seq INTEGER PRIMARY KEY REFERENCES outbox(seq), available REAL NOT NULL, history_only INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS progress(partition_id INTEGER PRIMARY KEY, next_offset INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS components(name TEXT PRIMARY KEY, at REAL NOT NULL, status TEXT NOT NULL);
"""


class Refusal(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason
        super().__init__(reason)


def initialize(path):
    with closing(sqlite3.connect(path, timeout=2)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0,1):
            raise ValueError("Incompatible platform database")
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("BEGIN IMMEDIATE;\n"+SCHEMA+"\nPRAGMA user_version=1; COMMIT;")


@contextmanager
def connect(path, *, write=False):
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def encode(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def quarantine(db, payload, reason, at):
    db.execute("INSERT INTO quarantine(digest,reason,at) VALUES(?,?,?)",
               (sha256(payload).hexdigest(), reason, at))


def accept_batch(path, actor, batch, received, capacity=100000):
    batch.check(actor, received)
    inserted = 0
    with connect(path, write=True) as db:
        db.execute("DELETE FROM admissions WHERE at<=?", (received-1,))
        if db.execute("SELECT COUNT(*) FROM admissions WHERE source=?", (actor.name,)).fetchone()[0] >= 50:
            raise Refusal(429, "Source limit reached")
        db.execute("INSERT INTO admissions VALUES(?,?)", (actor.name, received))
        for event in batch.events:
            key = (actor.scope, actor.name, event.id)
            payload = encode(event.model_dump())
            existing = db.execute("SELECT payload FROM outbox WHERE scope=? AND source=? AND event_id=?", key).fetchone()
            if existing:
                if existing["payload"] != payload:
                    raise Refusal(409, "Conflicting event identity")
                continue
            db.execute("INSERT INTO outbox(scope,source,event_id,service,received,payload) VALUES(?,?,?,?,?,?)",
                       (*key, event.service, received, payload))
            inserted += 1
        if inserted and db.execute("SELECT COUNT(*) FROM outbox WHERE delivered IS NULL").fetchone()[0] > capacity:
            raise Refusal(503, "Telemetry buffer full")
    return dict(receipt=uuid4().hex, accepted=inserted, duplicate=len(batch.events)-inserted)


def health(path, now, capacity):
    with connect(path) as db:
        count, oldest = db.execute("SELECT COUNT(*), MIN(received) FROM outbox WHERE delivered IS NULL").fetchone()
        components = {r["name"]: r["status"] if now-r["at"] <= 10 else "stale"
                      for r in db.execute("SELECT * FROM components")}
        rejected = db.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0]
    age = max(0, now-oldest) if oldest is not None else 0
    return dict(pending=count, capacity=capacity, oldest_s=age, components=components, rejected=rejected,
                degraded=count>=capacity or age>10 or components.get("stream")!="ready")
