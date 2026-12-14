"""Seal collection independently from measurement replay. Each run owns a fresh project."""

import argparse
import json
import re
from time import monotonic

from lab7 import evidence
from ops84.policy import compile_policy
from . import score, stack

ROOT = stack.ROOT
DOC = ROOT/"knowledge/transfer/voting.md"
NAMESPACE = "transfer/lab/ballot/voting"


def study(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}", name):
        raise ValueError("Invalid study name")
    return ROOT/"artifacts/v86"/name


def inputs():
    files = [DOC, stack.COMPOSE, ROOT/"requirements.txt", ROOT/"infra/Dockerfile.v86",
             ROOT/"infra/Dockerfile.v86.dockerignore", ROOT/"docs/plans/v86-transfer.md"]
    return dict(files={f.relative_to(ROOT).as_posix():evidence.digest(f) for f in files},
                code=evidence.code("lab86.stack","lab86.controller","lab86.score","lab86.study",
                                   "ops84.extract","ops84.policy","ops84.stream","ops85.patterns",
                                   "ops85.baseline","ops85.stream","ops85.store","lab84.evaluate",
                                   "ops811.sources","ops812.graph"),
                authority=False)


def freeze(root):
    def build(_):
        policy = compile_policy([DOC], NAMESPACE)
        if policy["gaps"] or set(policy["required"]) != set(stack.SERVICES):
            raise ValueError("Incomplete probe contract")
        return dict(policy=policy, schedule=score.SCHEDULE, targets=score.TARGET,
                    prior_events=0, heldout=8, training=9, cold=1)
    return evidence.publish(root/"protocol", inputs(), build)


def collect(root):
    config = dict(protocol=evidence.verify(root/"protocol", inputs()))
    def build(stage):
        start = monotonic()
        log = stack.exercise()
        evidence.write(stage/"observations.json", log)
        return dict(elapsed_s=round(monotonic()-start, 2), clock="real",
                    accepted=score.validate(log), authority=False)
    return evidence.publish(root/"collection", config, build)


def verify(root):
    protocol = evidence.verify(root/"protocol", inputs())
    seal = evidence.verify(root/"collection", dict(protocol=protocol))
    manifest = evidence.read(root/"protocol/report.json")
    if (manifest["schedule"] != list(score.SCHEDULE) or manifest["targets"] != score.TARGET
            or manifest["policy"] != compile_policy([DOC], NAMESPACE)):
        raise ValueError("Changed study")
    measured = evidence.read(root/"collection/report.json")
    data = score.evaluate(manifest["policy"], evidence.read(root/"collection/observations.json"))
    if measured["accepted"] != data["reconciled"] or measured["authority"] or data["authority"]:
        raise ValueError("Unverified collection")
    report = dict(protocol=protocol, collection=seal, elapsed_s=measured["elapsed_s"],
                  application="dockersamples/example-voting-app", revision="1df1971b6b289f9686d14df900d28b141b495ba6",
                  prior_events=0, **data)
    result = evidence.publish(root/"release", dict(collection=seal), lambda _:report)
    if {k:v for k,v in report.items() if k != "replay_s"} != {k:v for k,v in result.items() if k != "replay_s"}:
        raise ValueError("Scores do not reproduce")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze", "collect", "verify"])
    parser.add_argument("--study", required=True)
    args = parser.parse_args()
    root = study(args.study)
    if args.command == "freeze":
        print(freeze(root)["schedule"], evidence.verify(root/"protocol"))
    elif args.command == "collect":
        print(collect(root), evidence.verify(root/"collection"))
    else:
        result = verify(root)
        print(json.dumps(dict(summary=result["all_services"], reasons=result["reasons"],
                              decision=result["decision"], seal=evidence.verify(root/"release"))))
