"""Hash-linked local action records. Each append belongs to the same DB transaction as the mutation."""

from hashlib import sha256
import json

from .store import encode

SCHEMA = """
CREATE TABLE IF NOT EXISTS control_log(
    seq INTEGER PRIMARY KEY, payload BLOB NOT NULL, digest TEXT UNIQUE NOT NULL
);
"""


def verify(db):
    head = "0"*64
    last = {}
    for row in db.execute("SELECT * FROM control_log ORDER BY seq"):
        payload = row["payload"]
        head = sha256(head.encode()+payload).hexdigest()
        if head!=row["digest"]:
            raise ValueError("Broken action journal")
        record = json.loads(payload)
        if record["action"]:
            last[record["action"]["id"]] = record["action"]
    state = {row["id"]:dict(row) for row in db.execute("SELECT * FROM actions")}
    if state!=last:
        raise ValueError("Journal and action state disagree")
    return head


def append(db,at,actor,event,action=None,reason=None):
    previous = db.execute("SELECT digest FROM control_log ORDER BY seq DESC LIMIT 1").fetchone()
    head = previous[0] if previous else "0"*64
    raw = encode(dict(at=at,actor=actor,event=event,action=action,reason=reason))
    db.execute("INSERT INTO control_log(payload,digest) VALUES(?,?)",(raw,sha256(head.encode()+raw).hexdigest()))
