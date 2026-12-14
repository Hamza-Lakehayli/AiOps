"""Offline document onboarding and local JSON-lines monitoring."""

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys

from .policy import compile_policy, load, save
from .stream import Monitor, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    onboard = sub.add_parser("onboard")
    onboard.add_argument("documents", type=Path, nargs="+")
    onboard.add_argument("--namespace", required=True, help="organization/environment/journey/application")
    onboard.add_argument("--out", required=True, type=Path)
    sub.add_parser("inspect").add_argument("contract", type=Path)
    watch = sub.add_parser("watch")
    watch.add_argument("contract", type=Path)
    watch.add_argument("--follow", type=Path, help="Only consume new lines appended to this file")
    args = parser.parse_args()
    try:
        if args.command == "onboard":
            policy = compile_policy(args.documents, args.namespace)
            ref = save(policy, args.out)
            print(json.dumps(dict(contract=ref, nodes=len(policy["nodes"]), checks=len(policy["checks"]),
                                  gaps=policy["gaps"], required=policy["required"], authority=False), indent=2))
            return
        policy = load(args.contract)
        if args.command == "inspect":
            print(json.dumps(policy, ensure_ascii=False, indent=2))
            return
        if any(g["reason"] == "no_runnable_checks" for g in policy["gaps"]):
            parser.exit(1, "No versioned service with a documented check. Inspect the contract.\n")
        monitor = Monitor(policy)
        with (args.follow.open("rb") if args.follow else nullcontext(sys.stdin.buffer)) as stream:
            for record in records(stream, policy["defaults"]["max_line_bytes"], bool(args.follow)):
                print(json.dumps(monitor.ingest(record), allow_nan=False), flush=True)
    except KeyboardInterrupt:
        return
    except FileExistsError:
        parser.exit(1, "Contract already exists. Choose a new revision path.\n")
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError, RecursionError):
        parser.exit(1, "Invalid input. Check local files, namespace, declarations, versions and units.\n")


if __name__ == "__main__":
    main()
