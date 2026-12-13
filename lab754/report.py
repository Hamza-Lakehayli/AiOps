"""Verify sealed inputs and replay publication matching before releasing a decision."""

import argparse
import json

from lab7 import evidence
from lab751.metrics import match_pages
from lab752 import scoring
from lab753.report import check_notice
from ops7.rules import FAMILIES
from . import evaluate, live, metrics, protocol, recovery


def verify_service(row, delays, recipe):
    effect = row["recovery"]
    pages = row["v754"]["pages"][evaluate.DELAY]
    page = pages[0] if pages else None
    schedules = {arm:recovery.setup_cost(page, row[arm]["notices"]["short"]) for arm in evaluate.ARMS}
    expected = "no_incident"
    if delays:
        first = delays[0]["confirmed"]
        expected = ("censored" if first+600 > evaluate.END else
                    "premature" if any(t is not None and t < first for t,_ in schedules.values()) else "paired")
    if effect["status"] != expected or effect["page"] != page:
        raise ValueError("Wrong recovery denominator")
    snapshot = recovery.Pressure(**effect["pressure"]) if effect["pressure"] else None
    choice, projections = recovery.choose(snapshot) if page is not None else ((0, 0), {})
    if choice != tuple(effect["choice"]) or projections != effect["projections"]:
        raise ValueError("Unreproducible projection")
    for arm in recovery.ARMS:
        record = effect["arms"][arm]
        at, cost = schedules["v753" if arm == "v753" else "v754"]
        if arm == "passive" or at is None or at >= evaluate.END:
            at = None
        a,b = record["duration"]
        attempt = int(at is not None)
        if (record["start"] != at or record["starts"] != attempt or record["cost_s"] != a+b
                or record["setup_s"] != (0 if arm == "passive" else cost)
                or record["unavailable"] != int(attempt and not recipe["reserve_available"])
                or not 0 <= b <= a or (a > 0) != bool(attempt)
                or at is not None and (at < page or at+a > evaluate.END)):
            raise ValueError("Invalid start or capacity charge")
        if at is not None:
            if arm == "v753":
                if a > 450 or b not in (0, a):
                    raise ValueError("Invalid comparison lease")
            else:
                schedule = dict(**recovery.FIXED, staged=(480,120), predictive=choice)[arm]
                first, second = [min(t, evaluate.END-at) for t in schedule]
                if (a+b > recovery.BUDGET or b != second or a > first or
                        a < first and (arm in recovery.FIXED or record["reason"] != "stable"
                                       or record["unavailable"] or a % 30 or a < max(120, b+90))):
                    raise ValueError("Invalid staged release")
        elapsed = record["recovery_s"]
        if (not 0 <= record["completed"] <= effect["offered"]
                or not 0 <= record["late_jobs"] <= effect["offered"]
                or record["extra"] != max(0, record["episodes"]-len(delays))
                or (elapsed is not None) != (expected == "paired")
                or elapsed is not None and not 0 <= elapsed <= 600):
            raise ValueError("Invalid customer outcomes")
        if at is None or record["unavailable"]:
            if any(record[k] != effect["arms"]["passive"][k] for k in
                   ("completed", "late_jobs", "episodes", "delay_s", "recovery_s")):
                raise ValueError("Service credited without capacity")


def check_row(row, recipe):
    spans = {f:[s for s in row["episodes"] if s["family"] == f] for f in FAMILIES}
    delays = spans[evaluate.DELAY]
    if (sum(row["levels"].values())*5 != evaluate.END-evaluate.WARMUP
            or sum(row["sources"].values())*5 != evaluate.END
            or row["v753"]["notices"]["early"] != row["v754"]["notices"]["early"]
            or row["v753"]["detection"][evaluate.DELAY] != row["v754"]["detection"][evaluate.DELAY]):
        raise ValueError("Changed observation clock or reference")
    for arm in evaluate.ARMS:
        item = row[arm]
        for family in FAMILIES:
            data = item["detection"][family]
            pages = item["pages"][family]
            if (match_pages(spans[family], pages, data["exposure"], data["events"]) != data
                    or pages != sorted(set(pages)) or not 0 <= data["exposure"] <= evaluate.END-evaluate.WARMUP):
                raise ValueError("Incorrect page matching")
        notices = item["notices"]
        scores = item["forecasts"]
        hits = {k:check_notice(scores[k], notices[k], delays, k) for k in scoring.HORIZONS}
        early, short = hits["early"], hits["short"]
        if (any(pair not in notices[pair[1]] for pair in notices["short"])
                or any(b[0]-a[0] < 300 for a,b in zip(notices["short"], notices["short"][1:]))
                or scores["combined"] != dict(any_short_band=len(hits["near"] | hits["imminent"]),
                           any_operator_warning=len(early | short), short_only=len(short-early),
                           early_and_short=len(early & short),
                           urgency_updates=len(notices["near"])+len(notices["imminent"])-len(notices["short"]))):
            raise ValueError("Duplicate or invalid warning")
    verify_service(row, delays, recipe)


def offline(root):
    seal = evidence.verify(root/"evaluation", evaluate.inputs(root))
    manifest = evidence.read(root/"protocol/report.json")["records"]
    report = evidence.read(root/"evaluation/report.json")
    if (manifest != list(protocol.records()) or report !=
            dict(workloads=2400, observations=4800, clock="virtual", authority=False)):
        raise ValueError("Unexpected workload inventory")
    results = {}
    with (root/"evaluation/paired.jsonl").open(encoding="utf8") as stream:
        for split in protocol.REGIMES:
            groups = ([], [])
            for record in manifest:
                if record["recipe"]["split"] != split:
                    continue
                pair = [json.loads(next(stream)) for _ in groups]
                evaluate.previous.check([record], pair)
                for group, row in zip(groups, pair, strict=True):
                    check_row(row, record["recipe"])
                    group.append(row)
            for stress, group in enumerate(groups):
                results[split+("_stress" if stress else "")] = metrics.group(group, split, bool(stress))
        if stream.read().strip():
            raise ValueError("Extra measurements")
    return dict(**report, seal=seal, results=results, failures=metrics.failures(results))


def prospective(root):
    seal = evidence.verify(root/"live", live.inputs(root))
    report = evidence.read(root/"live/report.json")
    log = evidence.read(root/"live/timeline.json")
    if (report["end"]-report["start"] != live.DURATION or report["authority"] or report["clock"] != "real"
            or len(log)*5 != live.DURATION):
        raise ValueError("Unexpected shop trial")
    for i, pair in enumerate(log, 1):
        for arm in evaluate.ARMS:
            sample = pair[arm]
            if (sample["tick"] != report["start"]+5*i or sample["published"] < sample["tick"]
                    or sample["authority"] or sample["short"]["authority"]
                    or any(d["authority"] for d in sample["indicators"].values())):
                raise ValueError("Invalid clock or action authority")
        if 1170 < 5*i <= 1350 and pair["v754"]["source"] not in ("local_only", "blind"):
            raise ValueError("Missing transport interruption")
    actual = live.analyze(log, report["episodes"], report["end"])
    if any(report[k] != v for k,v in actual.items()):
        raise ValueError("Timeline and summary disagree")
    return dict(**report, seal=seal)


def decision(virtual, timed):
    reasons = metrics.failures(virtual["results"])
    if (not timed["integrity"] or not timed["reconciled"] or timed["missing"] or timed["unexpected"]
            or timed["starts"] or timed["matched"] != timed["offered"]*2 or timed["accepted"] != timed["offered"]
            or timed["completed"] != timed["offered"] or any(a["stale"] for a in timed["results"].values())):
        reasons.append("live:integrity")
    current = timed["results"]["v754"]
    for family in FAMILIES:
        data = current["families"][family]
        if data["total"] < 50 or data["exposure"] < 30*86400:
            reasons.append(f"live:{family}:support")
        if data["p95_s"] is None or data["p95_s"] >= 5:
            reasons.append(f"live:{family}:latency")
        useful = data["counts"].get("useful", 0)
        if not useful or useful < .9*data["emitted"] or useful < .85*data["total"]:
            reasons.append(f"live:{family}:quality")
    warning = current["forecasts"]["short"]
    hits = warning["counts"].get("useful", 0)
    if not hits or hits < .90*warning["total"] or hits < .95*sum(warning["counts"].values()):
        reasons.append("live:short:quality")
    return dict(decision="hold" if reasons else "review_only", reasons=reasons, authority=False)


def publish(root):
    virtual, timed = offline(root), prospective(root)
    inputs = dict(evaluation=virtual["seal"], live=timed["seal"],
                  code=evidence.code("lab754.metrics", "lab754.report", "lab753.metrics", "lab753.report",
                                     "lab7.metrics", "lab75.metrics"))
    result = dict(offline=virtual, live=timed, conclusion=decision(virtual, timed))
    if evidence.publish(root/"release", inputs, lambda _:result) != result:
        raise ValueError("Release does not reproduce")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["offline", "live", "verify"])
    parser.add_argument("--study", required=True)
    args = parser.parse_args()
    root = protocol.study(args.study)
    if args.command == "offline":
        print(offline(root)["failures"])
    elif args.command == "live":
        print(prospective(root))
    else:
        print(publish(root)["conclusion"], evidence.verify(root/"release"))
