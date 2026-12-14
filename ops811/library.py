"""Versioned application packages: stage, inspect, approve, withdraw and search."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import time

from ops7.profile import load_profile
from ops81.memory import digest
from ops81.retrieve import lexical, semantic
from ops812.graph import COMPUTE, IDENTIFIER, validate
from .sources import ingest

SCHEMA = """
CREATE TABLE IF NOT EXISTS packages(
    ref TEXT PRIMARY KEY, namespace TEXT NOT NULL, revision INTEGER NOT NULL,
    staged REAL NOT NULL, approved REAL, withdrawn REAL, body TEXT NOT NULL,
    UNIQUE(namespace,revision)
);
"""


def namespace(scope, journey, application):
    if (len(scope.split("/")) != 2
            or not all(IDENTIFIER.fullmatch(s) for s in (*scope.split("/"), journey, application))):
        raise ValueError("Invalid package scope")
    return f"{scope}/{journey}/{application}"


def compile_package(path):
    with path.open("rb") as stream:
        raw = stream.read(128*1024+1)
    if len(raw) > 128*1024:
        raise ValueError("Manifest too large")
    body = json.loads(raw)
    if (set(body) != {"scope", "journey", "application", "revision", "nodes", "edges", "sources"}
            or type(body["revision"]) is not int or not 1 <= body["revision"] <= 10**9):
        raise ValueError("Invalid manifest")
    body["namespace"] = namespace(body["scope"], body["journey"], body["application"])
    validate(body["nodes"], body["edges"])
    body["passages"] = ingest(path.parent, body.pop("sources"), set(body["nodes"]))
    return body


def store(home):
    return home/"application-context.sqlite"


def stage(home, path):
    body = compile_package(path)
    ref = digest(body)
    with closing(sqlite3.connect(store(home))) as db, db:
        db.executescript(SCHEMA)
        db.execute("""INSERT INTO packages(ref,namespace,revision,staged,body) VALUES(?,?,?,?,?)
                      ON CONFLICT(ref) DO NOTHING""",
                   (ref, body["namespace"], body["revision"], time.time(), json.dumps(body, sort_keys=True)))
    return ref


def unpack(row):
    ref, key, revision, staged, approved, withdrawn, raw = row
    body = json.loads(raw)
    if (digest(body) != ref or (body["namespace"], body["revision"]) != (key, revision)
            or key != namespace(body["scope"], body["journey"], body["application"])
            or approved is not None and approved < staged
            or withdrawn is not None and (approved is None or withdrawn < approved)):
        raise ValueError("Inconsistent package")
    return dict(**body, ref=ref, staged=staged, approved=approved, withdrawn=withdrawn)


def review(home, ref, action):
    if not store(home).is_file() or action not in ("approve", "withdraw"):
        raise ValueError("Unknown library or transition")
    with closing(sqlite3.connect(store(home))) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM packages WHERE ref=?", (ref,)).fetchone()
        if not row:
            raise ValueError("Unknown revision")
        package = unpack(row)
        now = time.time()
        if action == "approve":
            newer = db.execute("""SELECT 1 FROM packages WHERE namespace=? AND revision>=?
                                  AND approved IS NOT NULL""",
                               (package["namespace"], package["revision"])).fetchone()
            if newer or package["staged"] > now:
                raise ValueError("Revision already approved or superseded")
            db.execute("UPDATE packages SET approved=? WHERE ref=?", (now, ref))
        else:
            if not package["approved"] or package["withdrawn"] or package["approved"] > now:
                raise ValueError("Expected an approved revision")
            db.execute("UPDATE packages SET withdrawn=? WHERE ref=?", (now, ref))


def read(home, key, cutoff):
    """A withdrawn revision never revives a superseded one."""
    if not store(home).is_file():
        return None
    with closing(sqlite3.connect(store(home).resolve().as_uri()+"?mode=ro", uri=True)) as db:
        row = db.execute("""SELECT * FROM packages WHERE namespace=? AND approved<=?
                            ORDER BY revision DESC LIMIT 1""", (key, cutoff)).fetchone()
    if row is None:
        return None
    package = unpack(row)
    if package["withdrawn"] is not None:
        if package["withdrawn"] <= cutoff:
            return None
        package["withdrawn"] = None
    return package


def compatible(package, versions):
    expected = {k:v["version"] for k,v in package["nodes"].items() if v["kind"] in COMPUTE}
    return expected == versions


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def search(package, query, nodes, method="lexical", limit=5):
    if method not in ("lexical", "hybrid") or not 1 <= limit <= 10 or not 1 <= len(query) <= 1000:
        raise ValueError("Invalid retrieval request")
    if not set(nodes) <= set(package["nodes"]) or not normalize(query):
        raise ValueError("Unknown target or empty query")
    candidates = [p for p in package["passages"] if set(p["nodes"]).intersection(nodes)]
    if not candidates:
        return dict(method=method, hits=[])
    texts = [normalize(query), *(normalize(p["locator"]+" "+p["text"]) for p in candidates)]
    scores = lexical(texts)
    if method == "hybrid":
        try:
            similarities = semantic(texts)
            scores = [.6*a+.4*b if a or b >= .45 else 0 for a,b in zip(scores, similarities, strict=True)]
        except (ImportError, OSError, ValueError, RuntimeError):
            method = "lexical_fallback"
    hits = []
    for score, part in sorted(zip(scores, candidates), key=lambda pair:(-pair[0], pair[1]["id"])):
        if score <= 0 or len(hits) == limit:
            break
        hits.append(dict(**part, score=round(score, 6), citation=package["ref"]+":"+part["id"]))
    return dict(method=method, hits=hits)


def resolve(package, citation):
    ref, _, part_id = citation.partition(":")
    if ref == package["ref"]:
        for passage in package["passages"]:
            if part_id == passage["id"] == digest({k:v for k,v in passage.items() if k != "id"}):
                return passage
    raise ValueError("Unknown passage for this application revision")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stage").add_argument("manifest", type=Path)
    for cmd in ("show", "approve", "withdraw"):
        commands.add_parser(cmd).add_argument("ref")
    for cmd in ("search", "cite", "graph"):
        sub = commands.add_parser(cmd)
        sub.add_argument("text")
        sub.add_argument("--namespace", default="pilot/lab/checkout/shop")
        sub.add_argument("--at", type=float, help="Historical knowledge cutoff (Unix seconds)")
        if cmd == "search":
            sub.add_argument("--node", action="append")
            sub.add_argument("--retrieval", choices=["lexical", "hybrid"], default="lexical")
    args = parser.parse_args()
    home = load_profile().home
    try:
        if args.command == "stage":
            result = dict(draft=stage(home, args.manifest))
        elif args.command in ("approve", "withdraw"):
            review(home, args.ref, args.command)
            result = dict(ref=args.ref, transition=args.command)
        elif args.command == "show":
            with closing(sqlite3.connect(store(home).resolve().as_uri()+"?mode=ro", uri=True)) as db:
                row = db.execute("SELECT * FROM packages WHERE ref=?", (args.ref,)).fetchone()
                if not row:
                    raise ValueError("Unknown package")
                result = unpack(row)
        else:
            cutoff = time.time() if args.at is None else args.at
            if not 0 < cutoff <= time.time():
                raise ValueError("Invalid knowledge cutoff")
            package = read(home, args.namespace, cutoff)
            if package is None:
                raise ValueError("No approved revision")
            if args.command == "graph":
                from ops812.graph import explain
                result = explain(package, args.text, {}, cutoff)
            elif args.command == "cite":
                result = resolve(package, args.text)
            else:
                result = search(package, args.text, args.node or package["nodes"], args.retrieval)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, TypeError, KeyError, AttributeError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"Application package refused: {exc}\n")


if __name__ == "__main__":
    main()
