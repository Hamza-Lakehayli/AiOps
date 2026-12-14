"""Controlled cold-start checks. The test controller owns the labels, never the monitor."""

from collections import Counter
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter

from ops84.extract import fingerprint
from ops84.policy import compile_policy, load, save
from ops84.stream import Monitor
from .demo import DOCS, NAMESPACE

FIRST = 8_400_000
TREATMENTS = ("pressure", "dependency", "backlog", "healthy", "insufficient", "conflict")
APPLICATIONS = {
    "dispatch":(NAMESPACE, "portal", "v2", "routing", "v3"),
    "renderer":("studio/lab/export/renderer", "exports", "v4", "catalogue", "v1"),
}


def inject(treatment, seed, app):
    """Generate observations after onboarding. Treatment names are not observation fields."""
    rng = Random(seed)
    namespace, entry, release, downstream, version = APPLICATIONS[app]
    tick = 2_000_000_000
    events = []
    def send(service, version, trace="request", **measurements):
        events.append(dict(namespace=namespace, id=str(len(events)), at=tick+len(events)/10,
                           service=service, version=version, trace=trace, **measurements))
    if treatment == "backlog":
        send("rendu", "v3", queue_depth=rng.randint(90, 270), oldest_age_s=rng.uniform(95, 170))
        expected = "rendu", "backlog"
    elif treatment in ("dependency", "healthy"):
        slow = treatment == "dependency"
        for request in range(20):
            trace = str(request) if request < 19 else "request"
            send(downstream, version, trace=trace, duration_ms=rng.uniform(850, 1380) if slow else rng.uniform(22, 180),
                 cpu_ratio=rng.uniform(.12, .6), db_used=rng.randint(0, 12), db_wait_ms=rng.uniform(1, 100))
            if not slow:
                send(entry, release, trace=trace, status=200, duration_ms=rng.uniform(220, 375))
        expected = (downstream, "latency_p95") if slow else (None, None)
    else:
        capacity = 24 if app == "dispatch" else 16
        reading = dict(db_used=capacity, cpu_ratio=rng.uniform(.94,.99) if treatment == "conflict" else .35)
        if treatment != "insufficient":
            reading["db_wait_ms"] = rng.uniform(1201, 2000)
        send(downstream, version, **reading)
        expected = (downstream, "pool_pressure") if treatment == "pressure" else (None, None)
    if treatment not in ("backlog", "healthy"):
        send(entry, release, status=503)
    return events, expected


def verify(policy, report):
    if (report["authority"] or report["namespace"] != policy["namespace"]
            or report["contract"] != fingerprint(policy) or report["underlying_trigger"] != "unverified"):
        raise ValueError("Invalid boundary")
    for ref, source in report["citations"].items():
        if source != policy["references"][ref]:
            raise ValueError("Wrong citation")
    for fact in report["evidence"].values():
        if not fact["documents"] or not set(fact["documents"]) <= report["citations"].keys():
            raise ValueError("Uncited check")
    for hypothesis in report["hypotheses"]:
        for ref in hypothesis["support"]+hypothesis["against"]:
            if report["evidence"][ref]["service"] != hypothesis["service"]:
                raise ValueError("Cross-service evidence")
    if any(item["document"] not in report["citations"] for item in report["signatures"]):
        raise ValueError("Missing signature source")
    return len(report["citations"])


def evaluate():
    scores = {k:Counter() for k in TREATMENTS}
    applications = Counter()
    times, citations, refs = [], 0, {}
    for index, treatment in enumerate(TREATMENTS):
        for repeat in range(20):
            app = "renderer" if treatment == "backlog" or repeat % 2 else "dispatch"
            seed = FIRST+index*20+repeat
            with TemporaryDirectory() as directory:
                home = Path(directory)
                path = home/"contract.json"
                policy = compile_policy([DOCS/(app+".md")], APPLICATIONS[app][0])
                refs[app] = save(policy, path)
                monitor = Monitor(load(path))
                if monitor.events or policy["history_required"] or policy["learning"]:
                    raise ValueError("Not cold")
                events, (location, mechanism) = inject(treatment, seed, app)
                observed = []
                for event in events:
                    start = perf_counter()
                    report = monitor.ingest(event, event["at"]+.01)
                    times.append((perf_counter()-start)*1000)
                    citations += verify(policy, report)
                    observed.append(report)
                if list(home.iterdir()) != [path]:
                    raise ValueError("Unexpected stored telemetry")
            applications[app] += 1
            score = scores[treatment]
            score["runs"] += 1
            if location:
                alerts = [r for r in observed if r["status"] in ("suspected", "symptom")]
                first = alerts[0] if alerts else None
                score["first_location"] += int(bool(first and first["location"] == location))
                score["final_location"] += report["location"] == location
                if treatment == "dependency":
                    # A documented latency breach localizes the delay, not its mechanism.
                    score["expected_finding"] += int(report["status"] == "symptom" and
                        report["possible_mechanism"] is None and any(
                            h["cause"] == mechanism and h["status"] == "supported" for h in report["hypotheses"]))
                else:
                    score["expected_finding"] += report["possible_mechanism"] == mechanism
            else:
                score["no_diagnosis"] += all(r["possible_mechanism"] is None for r in observed)
                score["control_status"] += report["status"] == {
                    "healthy":"within_observed_limits", "insufficient":"unknown", "conflict":"conflicting"}[treatment]
                score["unsupported_alerts"] += sum(r["status"] in ("suspected","symptom") for r in observed)
    return dict(source="controlled_stream_fixtures", prior_events=0, first_seed=FIRST,
                trials=sum(applications.values()), applications=applications, documents=refs, scores=scores,
                measurements=len(times), references_checked=citations, processing_p95_ms=round(sorted(times)[int(.95*len(times))], 4),
                authority=False, training=False, decision="local_pilot_only")


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
