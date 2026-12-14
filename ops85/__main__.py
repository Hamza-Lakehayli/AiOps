"""Local shadow learning on a V8.4 contract, with explicit independent review."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sqlite3
import sys

from ops84.extract import fingerprint
from ops84.policy import load
from ops84.stream import records
from .store import ACTIONS, CAUSES, OUTCOMES, Journal
from .stream import Learner


def emit(value):
    print(json.dumps(value, allow_nan=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("watch", "inspect", "export", "healthy", "reject", "propose", "confirm", "forget", "rollback", "reset"):
        cmd = sub.add_parser(name)
        cmd.add_argument("contract", type=Path)
        cmd.add_argument("--home", type=Path, required=True)
        if name == "watch":
            cmd.add_argument("--follow", type=Path)
        if name in ("healthy", "reject", "propose", "confirm", "forget"):
            cmd.add_argument("ref")
        if name == "propose":
            cmd.add_argument("--incident", required=True)
        if name in ("propose", "confirm"):
            cmd.add_argument("--cause", choices=CAUSES, required=True)
        if name == "confirm":
            cmd.add_argument("--action", choices=ACTIONS, default="none")
            cmd.add_argument("--outcome", choices=OUTCOMES, default="unverified")
        if name == "rollback":
            cmd.add_argument("--revision", type=int, required=True)
        if name == "reset":
            cmd.add_argument("--expect-contract", required=True)
    args = parser.parse_args()
    try:
        policy = load(args.contract)
        if args.command == "watch":
            learner = Learner(policy, args.home)
            stream = args.follow.open("rb") if args.follow else nullcontext(sys.stdin.buffer)
            with stream as source:
                for record in records(source, policy["defaults"]["max_line_bytes"], bool(args.follow)):
                    emit(learner.ingest(record))
            emit(dict(closed=learner.close(), incomplete_discarded=len(learner.active), authority=False))
            return
        journal = Journal(args.home, fingerprint(policy))
        if args.command in ("inspect", "export"):
            emit(journal.inspect(args.command == "export"))
            return
        if args.command == "reset":
            version = journal.reset(args.expect_contract)
        elif args.command == "forget":
            version = journal.forget(args.ref)
        elif args.command == "rollback":
            version = journal.rollback(args.revision)
        elif args.command == "confirm":
            version = journal.confirm(args.ref, args.cause, args.action, args.outcome)
        elif args.command == "propose":
            version = journal.review(args.ref, "incident", incident=args.incident, proposal=args.cause)
        else:
            version = journal.review(args.ref, args.command)
        emit(dict(revision=version, authority=False))
    except KeyboardInterrupt:
        return
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error, OverflowError):
        parser.exit(1, "Learning request refused. Check the contract, workspace, window and review state.\n")


if __name__ == "__main__":
    main()
