"""Paired observation and mitigation over fresh passive service histories."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json

from lab7 import evidence, truth
from lab7.replay import simulate
from lab7.workloads import END, WARMUP
from lab75 import fit, telemetry
from lab751.metrics import match_pages
from lab752 import scoring
from ops7.rules import FAMILIES
from ops75.features import snapshots
from ops752.alerts import Router
from ops752.forecast import SHORT, ShortWarnings
from ops753.forecast import Empirical
from ops753.shadow import confidence, fuse, router
from . import protocol, recovery

ARMS = ("v752", "v753")
DELAY = "fulfilment_delay"


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol", protocol.inputs()),
                code=evidence.code("lab753.evaluate", "lab753.recovery", "ops753.shadow", "ops753.progress",
                                   "ops752.alerts", "ops751.alerts", "ops7.rules", "ops7.windows",
                                   "lab752.mitigation", "lab752.scoring", "lab751.metrics", "ops75.features"),
                lag=fit.LAG, end=END, warmup=WARMUP, authority=False)


def merge(raw, received, stress, seed):
    """The probe sees local committed transitions, not transport deliveries or labels.

    One missed poll per 31 and a 45 s common-mode outage inside the 180 s cut.
    No historical repair. A simultaneous gap is explicitly unknown.
    """
    merged, sources = [], []
    for i, (sample, observed) in enumerate(zip(raw, received, strict=True)):
        lost = stress and ((i+seed) % 31 == 0 or 2160 < sample.end <= 2205)
        row, source = fuse(observed, None if lost else sample)
        merged.append(row)
        sources.append(source)
    return merged, sources


def observe(rows, sources, spans, model=None):
    engine = router() if model is not None else Router()
    short = ShortWarnings()
    learner = Empirical(model) if model is not None else None
    notices = {name: [] for name in scoring.HORIZONS}
    events = {name: Counter() for name in FAMILIES}
    pages = {name: [] for name in FAMILIES}
    accepted, predicted, supported = [], [], []
    exposure, coverage, quality, paths = Counter(), Counter(), Counter(), Counter()
    updates = depth = 0
    for row, source in zip(rows, sources, strict=True):
        decisions = engine.step(row)
        published = row.end+fit.LAG
        delay = decisions[DELAY]
        warning = short.step(row, delay, published)
        learned = learner.step(warning, row.end) if learner else None
        if row.end <= WARMUP:
            continue
        paths[source] += 5
        quality[confidence(source, delay)] += 5
        for family, d in decisions.items():
            if d["event"]:
                events[family][d["event"]] += 1
            if d["visibility"] == "recheck":
                events[family]["uncertain_ticks"] += 1
            if d["value"] is not None:
                exposure[family] += 5
            if d["page"] and published <= END:
                if family == DELAY and not pages[family]:
                    depth = row.depth or 0
                pages[family].append(published)
        if any(decisions[f]["value"] is not None for f in FAMILIES[:2]):
            coverage["gateway"] += 5
        if delay["value"] is not None:
            coverage["fulfilment"] += 5
        if published > END or not warning["usable"]:
            continue
        accepted.append(published)
        if learned and learned["support"]:
            supported.append(published)
            if learned["warning"]:
                predicted.append((published, learned["band"]))
        if warning["event"]:
            band = warning["band"]
            notices[band].append((published, band))
            if warning["event"] == "warning":
                notices["short"].append((published, band))
            else:
                updates += 1
    detection = {f: match_pages(spans[f], pages[f], exposure[f], events[f]) for f in FAMILIES}
    result = dict(detection=detection, coverage=coverage, quality=quality, sources=paths, pages=pages)
    if learner:
        counts, leads, _ = scoring.match(predicted, spans[DELAY], END, "short")
        result["empirical"] = dict(total=len(spans[DELAY]), counts=counts, seconds=leads,
                                   exposure=len(supported)*5, publications=predicted)
    context = dict(rows=snapshots(rows), events=spans[DELAY], notices=notices,
                   accepted=accepted, updates=updates)
    return result, context, depth


def complete(item, sample, policy):
    notices = sample["notices"]
    notices["early"] = [(t, "early") for t in fit.publications(sample, policy) if t <= END]
    opportunities = {name: sample["accepted"] for name in (*SHORT, "short")}
    opportunities["early"] = [r["tick"]+fit.LAG for r in sample["rows"]
                              if r["features"] and r["tick"]+fit.LAG <= END]
    item["forecasts"] = scoring.summarize(sample["events"], notices, opportunities, END)
    item["forecasts"]["combined"]["urgency_updates"] = sample["updates"]
    item["notices"] = notices


def setup(path):
    global policy, bundle, model
    fit.low_priority()
    trained, bundle = fit.load(protocol.BASE)
    policy = trained["policy"]["selected"]
    model = evidence.read(path/"protocol/report.json")["model"]
    if policy != dict(method="probability", threshold=.8, persistence=2) or not model:
        raise ValueError("Unexpected forecast policy")


def batch(records):
    output, samples, targets = [], [], []
    for record in records:
        tape = protocol.tape(record)
        run = simulate(tape)
        episodes = truth.episodes(run.attempts, run.jobs(), 0, END)["episodes"]
        spans = {f: [s for s in episodes if s["family"] == f] for f in FAMILIES}
        raw = telemetry.collect(run)
        for stress in (False, True):
            rows, loss = telemetry.deliver(raw, tape.recipe, stress)
            merged, sources = merge(raw, rows, stress, tape.recipe.seed)
            result = dict(key=record["key"], profile=tape.recipe.profile, split=tape.recipe.split,
                          stress=stress, episodes=episodes, loss=loss)
            original = ["transport" if row.worker else "blind" for row in rows]
            for arm, data, labels, learned in (("v752", rows, original, None), ("v753", merged, sources, model)):
                item, sample, depth = observe(data, labels, spans, learned)
                result[arm] = item
                targets.append(item)
                samples.append(sample)
                if arm == "v753":
                    pages = item["pages"][DELAY]
                    result["recovery"] = recovery.compare(tape, run, spans[DELAY], pages[0] if pages else None,
                                                          sample["notices"]["short"], depth)
            output.append(result)
    fit.score_rows(bundle, samples)
    for item, sample in zip(targets, samples, strict=True):
        complete(item, sample, policy)
    return output


def check(records, rows):
    expected = [(r["key"], r["recipe"]["profile"], r["recipe"]["split"], s)
                for r in records for s in (False, True)]
    if [(r["key"], r["profile"], r["split"], r["stress"]) for r in rows] != expected:
        raise ValueError("Unpaired or reordered workload")
    for clean, stress in zip(rows[::2], rows[1::2], strict=True):
        if (clean["episodes"] != stress["episodes"] or
                clean["recovery"]["offered"] != stress["recovery"]["offered"]):
            raise ValueError("Telemetry changed customer history")


def run(root, workers):
    provenance = inputs(root)
    def build(stage):
        records = evidence.read(root/"protocol/report.json")["records"]
        if records != list(protocol.records()):
            raise ValueError("Changed inventory")
        folder = root/"batches"/evidence.fingerprint(provenance)
        folder.mkdir(parents=True, exist_ok=True)
        parts = [(folder/f"{i:04d}.json", records[i:i+12]) for i in range(0, len(records), 12)]
        total = 0
        with (ProcessPoolExecutor(max_workers=workers, initializer=setup, initargs=(root,)) as pool,
              (stage/"paired.jsonl").open("w", encoding="utf8", newline="\n") as stream):
            missing = {path: pool.submit(batch, part) for path, part in parts if not path.exists()}
            for path, part in parts:
                if path in missing:
                    rows = missing.pop(path).result()
                    check(part, rows)
                    tmp = path.with_suffix(".tmp")
                    tmp.write_bytes(json.dumps(dict(rows=rows, seal=evidence.fingerprint([provenance, rows])),
                                               allow_nan=False, separators=(",", ":")).encode())
                    tmp.replace(path)
                else:
                    saved = evidence.read(path)
                    rows = saved["rows"]
                    if saved["seal"] != evidence.fingerprint([provenance, rows]):
                        raise ValueError("Changed checkpoint")
                    check(part, rows)
                for row in rows:
                    stream.write(json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n")
                total += len(rows)
                if total % 480 == 0:
                    print("Matched", total, flush=True)
        return dict(workloads=len(records), observations=total, clock="virtual", authority=False)
    return evidence.publish(root/"evaluation", provenance, build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--study", required=True)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    root = protocol.study(args.study)
    print(run(root, args.workers), evidence.verify(root/"evaluation"))
