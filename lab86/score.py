"""Blind observation mapping followed by controller-side scoring against withheld treatments."""

from collections import Counter
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from lab84.evaluate import verify
from ops84.stream import Monitor
from ops85.stream import Learner
from .controller import COUNT, SCHEDULE, STEP
from .stack import SERVICES

TARGET = {"queue":"redis", "db":"db", "cache":"cache", "burst":"worker"}
METRICS = {name:{"duration_ms"} for name in SERVICES}
METRICS["vote"] = {"duration_ms", "status"}
METRICS["worker"] = {"oldest_age_s", "queue_depth"}


def validate(log):
    if (len(log) != len(SCHEDULE)+2 or log[0]["kind"] != "ready" or log[0]["smoke"]
            or log[0]["versions"]["external_route"] or log[-1]["kind"] != "cost"):
        raise ValueError("Incomplete or unisolated trial")
    start, total, previous = log[1]["start"], 0, 0
    if start % 60 or start//21600 != (start+60*len(SCHEDULE)-1)//21600:
        raise ValueError("Invalid minute or season")
    for i, (row, treatment) in enumerate(zip(log[1:-1], SCHEDULE, strict=True)):
        if (row["index"] != i or row["kind"] != "window" or row["start"] != start+60*i
                or len(row["samples"]) != COUNT):
            raise ValueError("Missing or reordered window")
        for n, sample in enumerate(row["samples"]):
            total += 1
            if n == 2 and treatment.startswith("burst_"):
                total += 110 if treatment.endswith("_long") else 5
            if (sample["accepted"] != total or not previous <= sample["committed"] <= total
                    or not row["start"]+n*STEP <= sample["issued"] <= sample["at"] < row["start"]+(n+1)*STEP
                    or set(sample["measured"]) != set(SERVICES) or set(sample["metrics"]) != set(SERVICES)
                    or sample["metrics"]["vote"]["status"] != 200):
                raise ValueError("Invalid sampling clock or receipts")
            previous = sample["committed"]
            for service, values in sample["metrics"].items():
                if (not sample["issued"] <= sample["measured"][service] <= sample["at"]
                        or set(values) != METRICS[service]
                        or any(type(x) not in (int,float) or not isfinite(x) or x < 0 for x in values.values())):
                    raise ValueError("Unregistered measurement or clock")
        if row["reconciled"] != total or not any(s["cache_hit"] for s in row["samples"]):
            raise ValueError("Unreconciled window or inactive cache")
    return total


def events(policy, samples):
    """No schedule, receipt counters, target service or fault metadata is an engine input."""
    for sample in samples:
        for service, at in sorted(sample["measured"].items(), key=lambda x:(x[1], x[0])):
            yield dict(namespace=policy["namespace"], service=service, version=policy["nodes"][service]["version"],
                       id=str(round(at*1000000)), at=at, **sample["metrics"][service])


def observe(policy, samples, start, journal):
    """Replay one episode with fresh buffers, actual measured clocks and earlier reviewed history."""
    now = [start]
    cold = Monitor(policy)
    learned = Learner(policy, journal, lambda:now[0])
    detected, mechanisms, refs = {}, set(), 0
    for event in events(policy, samples):
        now[0] = event["at"]
        reference = cold.ingest(event, now[0])
        copy = learned.ingest(event)
        if (copy["cold"] != reference or copy["closed"] or copy["authority"]
                or reference["status"] == "rejected"):
            raise ValueError("Changed cold decision or rejected sample")
        refs += verify(policy, reference)
        if reference["status"] in ("suspected", "symptom", "conflicting"):
            detected.setdefault(event["service"], round(event["at"]-start, 4))
        if reference["possible_mechanism"]:
            mechanisms.add(reference["possible_mechanism"])
    now[0] = start+60
    windows = learned.close()
    if len(windows) != len(SERVICES) or any(x["window"]["count"] != COUNT or x["authority"] for x in windows):
        raise ValueError("Unreconciled learning windows")
    additions = sorted(w["window"]["service"] for w in windows if w["comparison"]["advisory"])
    combined = dict(detected)
    for service in additions:
        combined.setdefault(service, 60)
    return dict(cold=detected, combined=combined, learned_only=additions,
                mechanisms=sorted(mechanisms), references=refs,
                support={w["window"]["service"]:w["comparison"]["support"] for w in windows}), windows, learned


def classify(observations, treatment, issued):
    """Scoring occurs after ranking. Failures are never passed to the monitor as features."""
    family, level = treatment.split("_")
    target = TARGET[family]
    result = dict(treatment=treatment, target=target, control=level == "short",
                  auxiliary=target == "cache", **observations)
    for mode in ("cold", "combined"):
        hits = observations[mode]
        order = sorted(hits, key=lambda s:(hits[s], s))
        result[mode] = dict(order=order, first=bool(order and order[0] == target),
                            top3=target in order[:3],
                            delay_s=round(hits[target]-issued, 4) if target in hits else None)
    return result


def summary(rows):
    bad = [r for r in rows if not r["control"]]
    controls = [r for r in rows if r["control"]]
    result = dict(positive=len(bad), controls=len(controls), control_service_minutes=len(controls)*len(SERVICES))
    for arm in ("cold", "combined"):
        result[arm] = dict(top1=sum(r[arm]["first"] for r in bad), top3=sum(r[arm]["top3"] for r in bad),
                           abstained=sum(not r[arm]["order"] for r in bad),
                           false_windows=sum(bool(r[arm]["order"]) for r in controls),
                           false_service_minutes=sum(len(r[arm]["order"]) for r in controls),
                           delays_s=[r[arm]["delay_s"] for r in bad])
    return result


def evaluate(policy, log):
    accepted = validate(log)
    rows, refs, reviews = [], 0, Counter()
    started = perf_counter()
    with TemporaryDirectory() as tmp:
        journal = Path(tmp)
        for item, treatment in zip(log[1:-1], SCHEDULE, strict=True):
            result, summaries, learner = observe(policy, item["samples"], item["start"], journal)
            refs += result["references"]
            if item["index"] == 0:
                if any(result["support"].values()):
                    raise ValueError("Unexpected cold history")
                initial = classify(result, treatment, item["samples"][2]["issued"]-item["start"])
            elif treatment == "training":
                if not result["cold"]:
                    for window in summaries:
                        if window["phase"] == "pending":
                            learner.journal.review(window["ref"], "healthy")
                            reviews[window["window"]["service"]] += 1
            else:
                if any(result["support"][s] != reviews[s] for s in SERVICES):
                    raise ValueError("Holdout changed reference")
                rows.append(classify(result, treatment, item["samples"][2]["issued"]-item["start"]))
        if learner.journal.inspect()["revision"] != sum(reviews.values()):
            raise ValueError("Unexpected learned revision")
    full = summary(rows)
    app = summary([r for r in rows if not r["auxiliary"]])
    reasons = ["limited_exposure", "application_specific_adapter", "no_distributed_trace_or_causal_labels"]
    if any(reviews[s] < 8 for s in SERVICES):
        reasons.append("insufficient_support")
    if full["combined"]["false_windows"] > full["cold"]["false_windows"]:
        reasons.append("higher_false_alarm_cost")
    if app["combined"]["top1"] <= app["cold"]["top1"]:
        reasons.append("no_top1_gain")
    all_samples = [s for w in log[1:-1] for s in w["samples"]]
    return dict(initial=initial, test=rows, all_services=full, application_windows=app,
                cache_windows=summary([r for r in rows if r["auxiliary"]]), reviewed=reviews,
                measured_minutes=len(SCHEDULE), samples=len(all_samples), events=len(all_samples)*len(SERVICES),
                accepted=accepted, reconciled=accepted, citations=refs, cache_hits=sum(s["cache_hit"] for s in all_samples),
                versions=log[0]["versions"], cost=log[-1], replay_s=round(perf_counter()-started, 4),
                decision="hold", reasons=reasons, authority=False)
