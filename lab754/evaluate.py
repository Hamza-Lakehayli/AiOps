"""Matched confidence and service ledgers, with bounded resumable checkpoints."""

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
from lab753 import evaluate as previous
from ops7.rules import FAMILIES
from ops75.features import snapshots
from ops752.forecast import ShortWarnings
from ops753.shadow import router
from ops754.confidence import Confidence
from ops754.shadow import candidate
from . import protocol, recovery

ARMS = ("v753", "v754")
DELAY = "fulfilment_delay"


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol", protocol.inputs()),
                code=evidence.code("lab754.evaluate", "lab754.recovery", "ops754.shadow", "ops752.shadow",
                                   "lab753.evaluate", "lab753.recovery", "lab752.mitigation", "lab752.scoring",
                                   "lab751.metrics", "ops7.windows", "ops75.features"),
                warmup=WARMUP, end=END, lag=fit.LAG, authority=False)


def observe(rows, spans, models):
    engines = dict(v753=router(), v754=candidate())
    raw, policy = ShortWarnings(), Confidence(*models)
    pages = {arm:{f:[] for f in FAMILIES} for arm in ARMS}
    events = {arm:{f:Counter() for f in FAMILIES} for arm in ARMS}
    coverage = {arm:Counter() for arm in ARMS}
    notices = {arm:{name:[] for name in scoring.HORIZONS} for arm in ARMS}
    usable = {arm:[] for arm in ARMS}
    levels, updates = Counter(), Counter()
    page = snapshot = None
    depth = 0
    blind = set()
    for i, row in enumerate(rows):
        if not row.worker:
            blind.add(row.end)
        t = row.end+fit.LAG
        signals = {k:engine.step(row) for k,engine in engines.items()}
        delay = signals["v753"][DELAY]
        if delay != signals["v754"][DELAY]:
            raise ValueError("Changed delay detection")
        initial = raw.step(row, delay, t)
        trial = policy.step(row, delay, initial, t)
        if row.end <= WARMUP:
            continue
        levels[trial["level"]] += 1
        if page is None and delay["page"] and t <= END:
            page = t
            depth = row.depth or 0
            snapshot = recovery.pressure(rows[i-11:i+1])
        for arm, warning in (("v753", initial), ("v754", trial)):
            for family, decision in signals[arm].items():
                if decision["value"] is not None:
                    coverage[arm][family] += 5
                if decision["event"]:
                    events[arm][family][decision["event"]] += 1
                if decision["page"] and t <= END:
                    pages[arm][family].append(t)
            if any(signals[arm][f]["value"] is not None for f in FAMILIES[:2]):
                coverage[arm]["gateway"] += 5
            if not warning["usable"] or t > END:
                continue
            usable[arm].append(t)
            if warning["event"]:
                pair = (t, warning["band"])
                notices[arm][pair[1]].append(pair)
                if warning["event"] == "warning":
                    notices[arm]["short"].append(pair)
                else:
                    updates[arm] += 1
    items = {}
    for arm in ARMS:
        data = {f:match_pages(spans[f], pages[arm][f], coverage[arm][f], events[arm][f]) for f in FAMILIES}
        items[arm] = dict(pages=pages[arm], detection=data, coverage=dict(gateway=coverage[arm]["gateway"],
                          fulfilment=coverage[arm][DELAY]))
    context = dict(rows=snapshots(rows), events=spans[DELAY], notices=notices, usable=usable, updates=updates)
    return items, context, levels, (page, notices["v753"]["short"], notices["v754"]["short"], snapshot, blind, depth)


def setup(root):
    global models, bundle, policy
    fit.low_priority()
    models = protocol.models(root)
    trained, bundle = fit.load(protocol.former.BASE)
    policy = trained["policy"]["selected"]
    if policy != dict(method="probability", threshold=.8, persistence=2):
        raise ValueError("Unexpected early model")


def batch(records, training=False):
    output, contexts = [], []
    for record in records:
        tape = protocol.tape(record, training)
        run = simulate(tape)
        episodes = truth.episodes(run.attempts, run.jobs(), 0, END)["episodes"]
        spans = {f:[s for s in episodes if s["family"] == f] for f in FAMILIES}
        raw = telemetry.collect(run)
        for stress in (False, True):
            rows, loss = telemetry.deliver(raw, tape.recipe, stress)
            merged, sources = previous.merge(raw, rows, stress, tape.recipe.seed)
            items, context, levels, args = observe(merged, spans, models)
            result = dict(**items, key=record["key"], split=tape.recipe.split, profile=tape.recipe.profile,
                          stress=stress, episodes=episodes, levels=levels, sources=Counter(sources), loss=loss,
                          recovery=recovery.compare(tape, run, spans[DELAY], *args))
            output.append(result)
            contexts.append(context)
    fit.score_rows(bundle, contexts)
    for item, context in zip(output, contexts, strict=True):
        for arm in ARMS:
            previous.complete(item[arm], dict(rows=context["rows"], events=context["events"],
                              notices=context["notices"][arm], accepted=context["usable"][arm],
                              updates=context["updates"][arm]), policy)
    return output


def run(root, workers=2):
    provenance = inputs(root)
    def build(stage):
        records = evidence.read(root/"protocol/report.json")["records"]
        if records != list(protocol.records()):
            raise ValueError("Unexpected study recipes")
        cache = root/"batches"/evidence.fingerprint(provenance)
        cache.mkdir(parents=True, exist_ok=True)
        count = 0
        with (ProcessPoolExecutor(max_workers=workers, initializer=setup, initargs=(root,)) as pool,
              (stage/"paired.jsonl").open("w", encoding="utf8", newline="\n") as stream):
            for offset in range(0, len(records), 120):
                chunks = [(cache/f"{i:04d}.json", records[i:i+10]) for i in range(offset, offset+120, 10)]
                pending = {p:pool.submit(batch, part) for p,part in chunks if not p.exists()}
                for path, part in chunks:
                    if path in pending:
                        rows = pending.pop(path).result()
                        previous.check(part, rows)
                        tmp = path.with_suffix(".tmp")
                        saved = dict(rows=rows, seal=evidence.fingerprint([provenance, rows]))
                        tmp.write_bytes(json.dumps(saved, allow_nan=False, separators=(",", ":")).encode())
                        tmp.replace(path)
                    else:
                        saved = evidence.read(path)
                        rows = saved["rows"]
                        if saved["seal"] != evidence.fingerprint([provenance, rows]):
                            raise ValueError("Invalid checkpoint")
                        previous.check(part, rows)
                    for row in rows:
                        stream.write(json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n")
                    count += len(rows)
                print("Matched", count, flush=True)
        return dict(workloads=len(records), observations=count, clock="virtual", authority=False)
    return evidence.publish(root/"evaluation", provenance, build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--study", required=True)
    parser.add_argument("--workers", type=int, choices=[1, 2, 3], default=2)
    args = parser.parse_args()
    root = protocol.study(args.study)
    print(run(root, args.workers), evidence.verify(root/"evaluation"))
