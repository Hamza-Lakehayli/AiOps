"""Local, profile-bound knowledge store. Platform records are opened read-only."""

import argparse
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
import json
import sqlite3
import time

from ops7.profile import load_profile
from ops8.investigate import JOURNEY, SCOPE, investigate
from .catalog import CONTEXT, GUIDES

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
    ref TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL,
    body TEXT NOT NULL, created REAL NOT NULL, UNIQUE(name,revision)
);
CREATE TABLE IF NOT EXISTS reviews(
    ref TEXT NOT NULL REFERENCES documents(ref), decision TEXT NOT NULL,
    at REAL NOT NULL, PRIMARY KEY(ref,decision)
);
"""


def store(home):
    return home/"knowledge-v81.sqlite"


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def guide_documents():
    for guide in GUIDES:
        family, services = CONTEXT[guide.finding]
        yield dict(**asdict(guide), kind="runbook", scope=SCOPE, journey=JOURNEY, family=family,
                   versions=dict.fromkeys(services, "v1"))


def signal_tags(case):
    """Local severity and trend features, without raw IDs, timestamps or measurements."""
    tags = []
    for fact in case["evidence"]:
        value, code = fact["value"], fact["code"]
        if code == "net_jobs":
            width = fact["until_s"]-fact["from_s"]
            tags.append("rapid_growth" if value > width else "gradual_growth")
        elif code == "queue_depth":
            tags.append("deep_queue" if value >= 250 else "moderate_queue")
        elif code == "p95_ms":
            tags.append("long_payment" if value >= 1000 else "elevated_payment")
        elif code == "failed_spans" and fact["service"] == "gateway":
            tags.append("frequent_failure" if value["errors"] >= .1*value["total"] else "sporadic_failure")
    return sorted(set(tags))


def put(home, documents):
    """Appending the same revision is idempotent; replacing its content is forbidden."""
    refs = []
    with closing(sqlite3.connect(store(home))) as db, db:
        db.executescript(SCHEMA)
        for body in documents:
            ref = digest(body)
            db.execute("""INSERT INTO documents VALUES(?,?,?,?,?) ON CONFLICT(ref) DO NOTHING""",
                       (ref, body["key"], body["revision"], json.dumps(body, sort_keys=True), time.time()))
            refs.append(ref)
    return refs


def review(home, ref, decision):
    if decision not in ("approve", "withdraw") or not store(home).is_file():
        raise ValueError("Invalid review")
    with closing(sqlite3.connect(store(home))) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body,created FROM documents WHERE ref=?", (ref,)).fetchone()
        if not row or digest(json.loads(row[0])) != ref or row[1] > time.time():
            raise ValueError("Unknown or changed revision")
        previous = dict(db.execute("SELECT decision,at FROM reviews WHERE ref=?", (ref,)))
        if (decision == "approve" and previous) or (decision == "withdraw" and set(previous) != {"approve"}):
            raise ValueError("Invalid review transition")
        db.execute("INSERT INTO reviews VALUES(?,?,?)", (ref, decision, time.time()))


def documents(home, cutoff, *, listing=False):
    """Select the newest approved revision first; withdrawal never revives an older one."""
    path = store(home)
    if not path.is_file():
        return []
    result, seen = [], set()
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        rows = db.execute("""SELECT d.ref,d.name,d.revision,d.body,d.created,a.at,w.at
            FROM documents d
            LEFT JOIN reviews a ON a.ref=d.ref AND a.decision='approve' AND a.at<=?
            LEFT JOIN reviews w ON w.ref=d.ref AND w.decision='withdraw' AND w.at<=?
            WHERE d.created<=? ORDER BY d.name,d.revision DESC""", (cutoff, cutoff, cutoff))
        for ref,name,revision,raw,created,approved,withdrawn in rows:
            body = json.loads(raw)
            if (digest(body) != ref or (body["key"], body["revision"]) != (name,revision)
                    or approved is not None and approved < created):
                raise ValueError("Corrupt knowledge revision")
            if body["scope"] != SCOPE or body["journey"] != JOURNEY:
                continue
            state = "draft" if approved is None else "withdrawn" if withdrawn is not None else "approved"
            if approved is not None:
                if name in seen:
                    state = "superseded"
                seen.add(name)
            if listing or state == "approved":
                result.append(dict(**body, ref=ref, state=state, approved_at=approved))
    return result


def resolved_document(path, uid):
    case = investigate(path, uid)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        row = db.execute("""SELECT h.at FROM incident_history h JOIN incidents i ON h.incident=i.id
            WHERE i.scope=? AND i.journey=? AND i.id=? AND i.state='resolved'
            AND h.revision=i.revision AND h.transition='recovered' AND h.actor='detector'""",
                         (SCOPE, JOURNEY, uid)).fetchone()
    finding = case["finding"]
    if not row or not case["cutoff"] < row[0] <= time.time() or finding not in CONTEXT or not case["versions"]:
        raise ValueError("Expected a recovered, supported, versioned case")
    source = digest([SCOPE, JOURNEY, uid])
    facts = sorted({f["code"] for f in case["evidence"] if f["id"] in case["hypotheses"][0]["support"]})
    return dict(key="case-"+source, revision=1, kind="incident", scope=SCOPE, journey=JOURNEY,
                family=case["family"], finding=finding, versions=case["versions"], source=source,
                resolved_at=row[0], observations=facts, tags=signal_tags(case), outcome="recovery_observed",
                seconds_to_recovery=round(row[0]-case["cutoff"], 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("install")
    commands.add_parser("list")
    commands.add_parser("capture").add_argument("--incident", required=True)
    for command in ("approve", "withdraw"):
        commands.add_parser(command).add_argument("ref")
    args = parser.parse_args()
    home = load_profile().home
    if not home.is_dir():
        parser.exit(1, "Initialize the local profile first.\n")
    try:
        if args.command == "install":
            put(home, guide_documents())
        elif args.command == "capture":
            print(put(home, [resolved_document(home/"platform.sqlite", args.incident)])[0])
            return
        elif args.command != "list":
            review(home, args.ref, args.command)
        print(json.dumps(documents(home, time.time(), listing=True), indent=2, ensure_ascii=False))
    except (ValueError, KeyError, TypeError, sqlite3.Error):
        parser.exit(1, "Knowledge operation refused. Check profile, revision and recovery status.\n")


if __name__ == "__main__":
    main()
