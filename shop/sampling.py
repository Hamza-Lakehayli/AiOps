"""Commit-ordered business events, isolated from the independent receipt journal."""

from .common import transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS signal_transitions(
    seq INTEGER PRIMARY KEY, order_id TEXT NOT NULL, stage TEXT NOT NULL,
    at REAL NOT NULL, elapsed_ms REAL NOT NULL, UNIQUE(order_id,stage)
);
CREATE TRIGGER IF NOT EXISTS signal_on_accept AFTER UPDATE OF accepted_at ON orders
WHEN NEW.accepted_at IS NOT NULL AND OLD.accepted_at IS NULL
BEGIN
    INSERT INTO signal_transitions(order_id,stage,at,elapsed_ms)
        VALUES(NEW.id,'accepted',NEW.accepted_at,0);
END;
CREATE TRIGGER IF NOT EXISTS signal_on_insert AFTER INSERT ON orders
WHEN NEW.accepted_at IS NOT NULL
BEGIN
    INSERT INTO signal_transitions(order_id,stage,at,elapsed_ms)
        VALUES(NEW.id,'accepted',NEW.accepted_at,0);
END;
CREATE TRIGGER IF NOT EXISTS signal_on_complete AFTER UPDATE OF completed_at ON orders
WHEN NEW.completed_at IS NOT NULL AND OLD.completed_at IS NULL
BEGIN
    INSERT INTO signal_transitions(order_id,stage,at,elapsed_ms)
        VALUES(NEW.id,'completed',NEW.completed_at,MAX(0,(NEW.completed_at-NEW.accepted_at)*1000));
END;
"""


def install(path):
    with transaction(path) as db:
        db.executescript("BEGIN IMMEDIATE;\n"+SCHEMA)
        return db.execute("SELECT COALESCE(MAX(seq),0) FROM signal_transitions").fetchone()[0]


def sample(path,cursor):
    with transaction(path,write=False) as db:
        depth,oldest = db.execute("SELECT COUNT(*),MIN(accepted_at) FROM orders WHERE status='accepted'").fetchone()
        transitions = db.execute("SELECT * FROM signal_transitions WHERE seq>? ORDER BY seq",(cursor,)).fetchall()
    return depth,oldest,transitions


def export(emitter,now):
    depth,oldest,rows = sample(emitter.jobs,emitter.sequence)
    accepted = sum(r["stage"]=="accepted" for r in rows)
    emitter.metric("queue_depth",depth,"jobs")
    emitter.metric("oldest_age",max(0,now-oldest) if depth else 0,"seconds")
    emitter.metric("arrivals",accepted,"jobs")
    emitter.metric("completions",len(rows)-accepted,"jobs")
    emitter.metric("slots",1,"workers")
    for row in rows:
        emitter.emit("business",observed=row["at"],stage=row["stage"],result="ok",
                     transaction_ref=row["order_id"],elapsed_ms=row["elapsed_ms"])
        emitter.sequence=row["seq"]
