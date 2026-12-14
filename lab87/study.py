"""Frozen PostgREST and PostgreSQL transfer replay. Never forward controller labels."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from lab7 import evidence
from lab85.workloads import APPS, Trial
from lab86.stack import ROOT, command
from ops84.stream import Monitor
from ops87.onboard import compile_documents
from ops87.otel import normalize
from ops87.signals import diagnose, persistence
from .controller import schedule

COMPOSE = ROOT/"infra/compose.v87.yml"
DOC = ROOT/"knowledge/transfer/catalog.md"
NAMESPACE = "studio/lab/inventory/catalog"


def inputs():
    files = [DOC, COMPOSE, ROOT/"requirements.txt", ROOT/"infra/Dockerfile.v87",
             ROOT/"infra/Dockerfile.v87.dockerignore", ROOT/"infra/catalog-v87.sql",
             ROOT/"docs/plans/v87-generalization.md", ROOT/"knowledge/cold-start/dispatch.md",
             ROOT/"knowledge/cold-start/renderer.md"]
    return dict(files={p.relative_to(ROOT).as_posix():evidence.digest(p) for p in files},
                code=evidence.code("lab87.controller","lab87.study","lab86.stack","lab85.workloads",
                    "ops87.onboard","ops87.otel","ops87.signals","ops84.stream","ops84.extract",
                    "ops84.policy","ops85.baseline","ops85.stream","ops85.store","ops85.patterns",
                    "ops811.sources","ops812.graph"),
                authority=False)


def run_lab(smoke):
    project = "aiops87-"+uuid4().hex[:16]
    compose = ["docker", "compose", "--project-name", project, "--file", str(COMPOSE)]
    if command(compose+["ps", "-aq"]).strip():
        raise RuntimeError("Nonempty lab")
    print("Isolated project:", project, flush=True)
    try:
        command(compose+["build","probe"], timeout=240)
        command(compose+["up","-d","--wait","--wait-timeout","90","db","api"], timeout=180)
        if command(["docker","network","inspect",project+"_default","--format","{{.Internal}}"]).strip() != "true":
            raise RuntimeError("Isolation required")
        ids = command(compose+["ps","-q"]).split()
        if len(ids) != 2 or any(json.loads(command(
                ["docker","inspect","--format","{{json .HostConfig.PortBindings}}",uid])) for uid in ids):
            raise RuntimeError("Unexpected services or host ports")
        options = ["-e","V87_SMOKE=yes"] if smoke else []
        raw = command(compose+["run","--no-deps","--rm","-T","-e","V87_ISOLATED=yes",*options,"probe"],
                      timeout=210)
        result = json.loads(raw)
        if result["external_route"] or result["smoke"] != smoke:
            raise ValueError("Invalid collection")
        return result
    finally:
        command(compose+["down","--volumes","--rmi","local","--timeout","5"])


def freeze(root):
    def build(_):
        policy = compile_documents([DOC], NAMESPACE)
        if policy["gaps"] or policy["lock_checks"]["catalog"]["threshold_ms"] != 150:
            raise ValueError("Invalid onboarding")
        return dict(policy=policy, schedule=schedule(), requests=120, prior_events=0)
    return evidence.publish(root/"protocol", inputs(), build)


def collect(root):
    config = dict(protocol=evidence.verify(root/"protocol", inputs()))
    def build(_):
        start = monotonic()
        result = run_lab(False)
        result["elapsed_s"] = round(monotonic()-start, 2)
        return result
    return evidence.publish(root/"collection", config, build)


def payload(receipt, include_wait):
    """Convert measured client-side timings, without inventing downstream spans."""
    attrs = [{"key":"http.response.status_code","value":{"intValue":str(receipt["status"])}}]
    if include_wait and receipt["wait"] is not None:
        attrs.append({"key":"aiops.db.lock_wait_ms","value":{"doubleValue":receipt["wait"]}})
    identity = evidence.fingerprint([receipt["start"], receipt["end"]])
    span = dict(traceId=identity[:32], spanId=identity[32:48], startTimeUnixNano=str(receipt["start"]),
                endTimeUnixNano=str(receipt["end"]), attributes=attrs, kind=3, name="GET /products")
    resource = dict(attributes=[dict(key=k, value=dict(stringValue=v)) for k,v in
                    (("service.name","catalog"), ("service.version","v14.1"), ("service.namespace",NAMESPACE))])
    return dict(resourceSpans=[dict(resource=resource, scopeSpans=[dict(spans=[span])])])


def replay(policy, requests, include_wait):
    monitor = Monitor(policy)
    streak = 0
    delays, waits = [], []
    first = None
    for receipt in requests:
        if receipt["status"] != 200 or receipt["matched"] is not True:
            raise ValueError("Invalid receipt")
        now = receipt["end"]/1e9
        (event, _, wait), = normalize(policy, "traces", payload(receipt, include_wait), now)
        result = monitor.ingest(event, now)
        if result["status"] == "rejected" or result["authority"]:
            raise ValueError("Rejected experiment data")
        direct = diagnose(policy, event, result, wait)
        if direct["document"] not in policy["references"] or direct["authority"]:
            raise ValueError("Invalid evidence")
        if wait is not None:
            waits.append(wait)
        delays.append(event["duration_ms"])
        streak = streak+1 if result["status"] == "symptom" else 0
        if first is None and streak == 2:
            first = dict(mechanism=direct["mechanism"], wait_state=direct["state"],
                         delay_ms=round((receipt["end"]-requests[0]["start"])/1e6, 2))
    return dict(first=first, peak_ms=round(max(delays), 2), observed_waits=len(waits),
                peak_wait_ms=max(waits, default=None))


def transfer(policy, collection):
    episodes = collection["episodes"]
    if collection["smoke"] or collection["external_route"] or len(episodes) != 24:
        raise ValueError("Wrong trial")
    previous = 0
    results = []
    for rows in episodes:
        if len(rows) != 5:
            raise ValueError("Incomplete episode")
        for row in rows:
            if not previous < row["start"] < row["end"]:
                raise ValueError("Unordered clock")
            previous = row["end"]
        cold = replay(policy, rows, False)
        enriched = replay(policy, rows, True)
        if bool(cold["first"]) != bool(enriched["first"]):
            raise ValueError("Wait collection changed detection")
        results.append((cold, enriched))
    groups = {}
    for name,(cold, enriched) in zip(schedule(), results, strict=True):
        group = groups.setdefault(name, dict(episodes=0, detected=0, latency_lock=0, measured_lock=0,
                                             delays_ms=[], peak_ms=[], wait_ms=[]))
        group["episodes"] += 1
        group["peak_ms"].append(enriched["peak_ms"])
        group["wait_ms"].append(enriched["peak_wait_ms"])
        if enriched["first"]:
            group["detected"] += 1
            group["latency_lock"] += cold["first"]["mechanism"] == "relation_lock"
            group["measured_lock"] += enriched["first"]["mechanism"] == "relation_lock"
            group["delays_ms"].append(enriched["first"]["delay_ms"])
    return groups


def behavioural():
    scores = {}
    for index, app in enumerate(APPS):
        groups = {}
        for repeat in range(20):
            with TemporaryDirectory() as tmp:
                stream = Trial(Path(tmp), app, 8_710_000+index*20+repeat)
                for i in range(8):
                    stream.healthy(100+i)
                for label, workload in (
                    ("slow", [(420,{})]*3),
                    ("spike", [(100,{}),(420,{}),(100,{})]),
                    ("drift", [(135,{}),(154,{}),(175,{})]),
                    ("novelty", [(110,{"pattern":"cache"})]*3),
                    ("gap", [(420,{}),(420,{"exclusion":"gap"}),(420,{})]),
                    ("documented", [(1800,{})]*3)):
                    stream.now += 120
                    previous = None
                    counts = groups.setdefault(label, Counter())
                    first_raw = first_persistent = None
                    for i,(duration, options) in enumerate(workload):
                        item, cold = stream.window(duration, **options)
                        if item["revision"] != 8 or item["authority"]:
                            raise ValueError("Changed held-out model")
                        signal = persistence(item, previous)
                        previous = item
                        if "gap" in item["window"]["exclusions"]:
                            counts["excluded"] += 1
                            continue
                        counts["eligible"] += 1
                        counts["cold"] += cold is not None
                        counts["raw"] += cold is not None or item["comparison"]["advisory"]
                        counts["persistent"] += cold is not None or signal["advisory"]
                        if cold is not None or item["comparison"]["advisory"]:
                            first_raw = first_raw or i*60+(cold if cold is not None else 60)
                        if cold is not None or signal["advisory"]:
                            first_persistent = first_persistent or i*60+(cold if cold is not None else 60)
                    counts["episodes"] += 1
                    for arm, delay in (("raw", first_raw), ("persistent", first_persistent)):
                        if delay is not None:
                            counts[arm+"_episodes"] += 1
                            counts[arm+"_delay_sum_s"] += delay
        scores[app] = groups
    return scores


def verify(root):
    protocol = evidence.verify(root/"protocol",inputs())
    seal = evidence.verify(root/"collection",dict(protocol=protocol))
    frozen = evidence.read(root/"protocol/report.json")
    if frozen["schedule"] != schedule() or frozen["policy"] != compile_documents([DOC],NAMESPACE):
        raise ValueError("Changed study")
    data = evidence.read(root/"collection/report.json")
    scores = transfer(frozen["policy"], data)
    learning = behavioural()
    result = dict(protocol=protocol, collection=seal, prior_events=0, receipts=120, postgres=data["postgres"],
                  elapsed_s=data["elapsed_s"], transfer=scores, learning=learning, decision="shadow_only",
                  authority=False, limits=["single_application", "lab_controls", "no_field_accuracy"])
    if evidence.publish(root/"release", dict(collection=seal), lambda _:result) != result:
        raise ValueError("Unreproducible results")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["smoke", "freeze", "collect", "verify"])
    parser.add_argument("--study", default="generalize01")
    args = parser.parse_args()
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}", args.study):
        parser.error("Invalid study")
    root = ROOT/"artifacts/v87"/args.study
    if args.command == "smoke":
        print(run_lab(True))
    elif args.command == "freeze":
        print(freeze(root)["requests"], evidence.verify(root/"protocol"))
    elif args.command == "collect":
        print(len(collect(root)["episodes"]), evidence.verify(root/"collection"))
    else:
        print(verify(root)["decision"], evidence.verify(root/"release"))
