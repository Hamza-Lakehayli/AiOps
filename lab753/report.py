"""Reconcile the paired ledger and prospective trials before releasing aggregate evidence."""

import argparse
import json

from lab7 import evidence
from lab751.metrics import match_pages
from lab752 import mitigation, scoring
from ops7.rules import FAMILIES
from ops752.forecast import SHORT
from . import evaluate, live, metrics, protocol, recovery


def check_notice(record, notices, spans, name):
    counts, leads, hits = scoring.match(notices, spans, evaluate.END, name)
    if (dict(counts) != record["counts"] or leads != record["seconds"] or record["total"] != len(spans)
            or not len(hits) <= record.get("opportunities", len(spans)) <= len(spans)
            or record.get("setup_possible", sum(t > 30 for t in leads)) != sum(t > 30 for t in leads)):
        raise ValueError("Invalid forecast credit")
    return hits


def check_service(row, spans, recipe):
    effect = row["recovery"]
    item = row["v753"]
    pages = item["pages"][evaluate.DELAY]
    page = pages[0] if pages else None
    notices = item["notices"]["short"]
    schedule, warning = mitigation.schedules(page, notices)
    expected = "no_incident"
    if spans:
        first = spans[0]["confirmed"]
        expected = ("censored" if first+mitigation.CAP > evaluate.END else
                    "premature" if any(t is not None and t < first for t in schedule.values()) else "paired")
    setup = sum(min(30, evaluate.END-t) for t, _ in notices)
    fixed = min(30, evaluate.END-page) if page is not None else 0
    if (effect["page"] != page or effect["status"] != expected or effect["fixed_prep_s"] != fixed
            or effect["prep_cost_s"] != setup+(fixed if warning is None else 0)):
        raise ValueError("Changed service timing or support")
    for arm in recovery.ARMS:
        measure = effect["arms"][arm]
        start = schedule.get("prepared" if arm == "adaptive" else arm)
        starts = int(start is not None and start < evaluate.END)
        cost = min(300, evaluate.END-start) if starts else 0
        if arm == "adaptive":
            duration, workers = measure["duration"], measure["workers"]
            if (measure["start"] != (start if starts else None) or not starts <= workers <= 2*starts
                    or not starts <= duration <= recovery.MAX_LEASE*starts
                    or starts and (start < page or start+duration > evaluate.END)):
                raise ValueError("Invalid adaptive reserve")
            cost = workers*duration
        seconds = measure["recovery_s"]
        if (measure["cost_s"] != cost or measure["starts"] != starts
                or measure["unavailable"] != int(starts and not recipe["reserve_available"])
                or not 0 <= measure["completed"] <= effect["offered"]
                or not 0 <= measure["late_jobs"] <= effect["offered"]
                or (seconds is not None) != (expected == "paired")
                or seconds is not None and not 0 <= seconds <= mitigation.CAP):
            raise ValueError("Invalid service cost or recovery credit")


def check_row(row, recipe):
    spans = {f: [s for s in row["episodes"] if s["family"] == f] for f in FAMILIES}
    delays = spans[evaluate.DELAY]
    for arm in evaluate.ARMS:
        item = row[arm]
        for name in ("quality", "sources"):
            if sum(item[name].values()) != evaluate.END-evaluate.WARMUP:
                raise ValueError("Missing observation time")
        for family in FAMILIES:
            data = item["detection"][family]
            pages = item["pages"][family]
            matched = match_pages(spans[family], pages, data["exposure"], data["events"])
            if (matched != data or pages != sorted(set(pages))
                    or not 0 <= data["exposure"] <= evaluate.END-evaluate.WARMUP):
                raise ValueError("Invalid detection credit")
        forecasts = item["forecasts"]
        notices = item["notices"]
        hits = {k: check_notice(forecasts[k], notices[k], delays, k) for k in scoring.HORIZONS}
        combined = forecasts["combined"]
        early, short = hits["early"], hits["short"]
        if (any(pair not in notices[pair[1]] for pair in notices["short"]) or
                combined != dict(any_operator_warning=len(early | short), short_only=len(short-early),
                                 early_and_short=len(early & short), any_short_band=len(hits["near"] | hits["imminent"]),
                                 urgency_updates=sum(len(notices[b]) for b in SHORT)-len(notices["short"]))):
            raise ValueError("Duplicate forecast success")
    empirical = row["v753"]["empirical"]
    check_notice(empirical, empirical["publications"], delays, "short")
    check_service(row, delays, recipe)


def offline(root):
    seal = evidence.verify(root/"evaluation", evaluate.inputs(root))
    manifest = evidence.read(root/"protocol/report.json")["records"]
    report = evidence.read(root/"evaluation/report.json")
    if (manifest != list(protocol.records()) or report !=
            dict(workloads=2400, observations=4800, clock="virtual", authority=False)):
        raise ValueError("Incomplete holdout manifest")
    results = {}
    with (root/"evaluation/paired.jsonl").open(encoding="utf8") as stream:
        for split in protocol.REGIMES:
            groups = ([], [])
            for record in manifest:
                if record["recipe"]["split"] != split:
                    continue
                pair = [json.loads(next(stream)) for _ in groups]
                evaluate.check([record], pair)
                for rows, row in zip(groups, pair, strict=True):
                    check_row(row, record["recipe"])
                    rows.append(row)
            for stress, rows in enumerate(groups):
                results[split+("_stress" if stress else "")] = metrics.group(rows, split, bool(stress))
        if stream.read().strip():
            raise ValueError("Extra observations")
    return dict(**report, seal=seal, results=results, reasons=metrics.failures(results))


def prospective(root, name):
    seal = evidence.verify(root/name, live.inputs(root, name))
    report = evidence.read(root/name/"report.json")
    log = evidence.read(root/name/"timeline.json")
    if (len(log) != live.DURATION//5 or report["end"]-report["start"] != live.DURATION
            or name != report["trial"] or report["authority"] or report["clock"] != "real"):
        raise ValueError("Invalid trial or timing")
    for i, pair in enumerate(log, 1):
        for arm in evaluate.ARMS:
            sample = pair[arm]
            if (sample["tick"] != report["start"]+i*5 or sample["published"] < sample["tick"]
                    or sample["authority"] or sample["short"]["authority"]
                    or any(d["authority"] for d in sample["indicators"].values())):
                raise ValueError("Invalid clock or unexpected authority")
        trial = pair["v753"]
        if trial["learned"]["authority"] or (trial["outlook"] and trial["outlook"]["authority"]):
            raise ValueError("Invalid advisory")
    if (report["local_only"] != sum(p["v753"]["source"] == "local_only" for p in log)
            or report["results"] != live.analyze(log, report["episodes"], report["end"])):
        raise ValueError("Unreconciled live timeline")
    return dict(**report, seal=seal)


def decision(virtual, trials):
    reasons = metrics.failures(virtual["results"])
    for name in live.TRIALS:
        trial = trials.get(name)
        if not trial:
            reasons.append(name+":missing")
            continue
        if (not trial["integrity"] or not trial["reconciled"] or trial["missing"] or trial["unexpected"]
                or trial["starts"] or trial["matched"] != trial["offered"]*2
                or any(arm["stale"] for arm in trial["results"].values())
                or trial["completed"] != trial["offered"] or trial["accepted"] != trial["offered"]):
            reasons.append(name+":integrity")
        current = trial["results"]["v753"]
        for family in FAMILIES:
            data = current["families"][family]
            if data["total"] < 50 or data["exposure"] < 30*86400:
                reasons.append(f"{name}:{family}:support")
            if data["p95_s"] is None or data["p95_s"] >= 5:
                reasons.append(f"{name}:{family}:latency")
            useful = data["counts"].get("useful", 0)
            if not useful or useful < .90*data["emitted"] or useful < (.8 if name == "blackout" else .9)*data["total"]:
                reasons.append(f"{name}:{family}:quality")
            if (data["emitted"]-useful)*86400 >= data["exposure"]:
                reasons.append(f"{name}:{family}:budget")
        for band in scoring.HORIZONS:
            data = current["forecasts"][band]
            useful = data["counts"].get("useful", 0)
            if not useful or useful < .85*data["total"] or useful < .9*sum(data["counts"].values()):
                reasons.append(f"{name}:{band}:quality")
    return dict(decision="hold" if reasons else "review_only", reasons=reasons, authority=False)


def publish(root):
    virtual = offline(root)
    trials = {name: prospective(root, name) for name in live.TRIALS}
    inputs = dict(evaluation=virtual["seal"], trials={k:v["seal"] for k, v in trials.items()},
                  code=evidence.code("lab753.metrics", "lab753.report", "lab7.metrics", "lab75.metrics"))
    result = dict(offline=virtual, live=trials, conclusion=decision(virtual, trials))
    if evidence.publish(root/"release", inputs, lambda _:result) != result:
        raise ValueError("Aggregate does not reproduce")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["offline", "live", "verify"])
    parser.add_argument("--study", required=True)
    args = parser.parse_args()
    root = protocol.study(args.study)
    if args.command == "offline":
        print(offline(root)["reasons"])
    elif args.command == "live":
        for name in live.TRIALS:
            print(name, prospective(root, name))
    else:
        print(publish(root)["conclusion"], evidence.verify(root/"release"))
