"""Freeze on development only. Do not issue pages or actions."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import os
import pickle

import numpy as np
import psutil

from lab7 import evidence,selection,truth
from lab7.replay import simulate
from lab7.workloads import END
from ops75 import forecast
from ops75.features import snapshots
from . import protocol,telemetry

QUANTILES=(.80,.90,.95,.97,.98,.99,.995,.999,1.)
LAG=1


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol",protocol.inputs()),version=forecast.VERSION,
                code=evidence.code("lab75.fit","lab75.telemetry","ops75.forecast","ops75.observations",
                                   "ops75.features","lab7.selection"),quantiles=QUANTILES,
                training="clean+stress",lag_s=LAG,calibration="sigmoid",authority=False)


def low_priority():
    if os.name=="nt":
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)


def example(record,spans,bins,stress):
    recipe=record["recipe"]
    rows=snapshots(bins)
    for r in rows:
        r["label"]=selection.label(r["tick"]+LAG,spans)
    return dict(seed=recipe["seed"],split=recipe["split"],profile=recipe["profile"],
                stress=stress,events=spans,rows=rows)


def development(record):
    tape=protocol.tape(record,protocol.DEV)
    run=simulate(tape)
    spans=[e for e in truth.episodes(run.attempts,run.jobs(),0,END)["episodes"] if e["family"]=="fulfilment_delay"]
    raw=telemetry.collect(run)
    return [example(record,spans,telemetry.deliver(raw,tape.recipe,stress)[0],stress) for stress in (False,True)]


def score_rows(bundle,runs):
    rows=[row for run in runs for row in run["rows"]]
    for row,result in zip(rows,forecast.score(bundle,[r["features"] for r in rows]),strict=True):
        row["scores"]=result


def publications(run,policy):
    engine=selection.Notifications(policy)
    return [r["tick"]+LAG for r in run["rows"] if engine.emit(r["tick"],r["scores"],r["tick"]+LAG)]


def exposure(run):
    return sum(60 for row in run["rows"] if row["tick"]<END and row["features"] is not None)


def measure(runs,policy):
    counts=Counter()
    for run in runs:
        counts.update(selection.match(publications(run,policy),run["events"])[0])
    return selection.summarize(counts,sum(len(r["events"]) for r in runs),sum(r["exposure"] for r in runs)/86400)


def select(runs):
    if any(r["split"]!="selection" for r in runs):
        raise ValueError("Only selection may set thresholds")
    for run in runs:
        run["exposure"]=exposure(run)
    groups={"clean":[r for r in runs if not r["stress"]],"stress":[r for r in runs if r["stress"]]}
    attempts=[]
    for method in forecast.METHODS:
        values=[row["scores"][method] for r in runs for row in r["rows"] if row["scores"][method] is not None]
        if not values:
            continue
        grid=[i/10 for i in range(1,10)] if method=="probability" else sorted(set(np.quantile(values,QUANTILES).tolist()))
        for threshold in grid:
            for persistence in (1,2):
                policy=dict(method=method,threshold=threshold,persistence=persistence)
                measures={k:measure(v,policy) for k,v in groups.items()}
                good=all(m["useful"] and (m["precision"] or 0)>=.85 and m["burden"]<1 for m in measures.values())
                attempts.append(dict(policy=policy,measures=measures,eligible=good))
    def order(attempt):
        p=attempt["policy"]
        both=attempt["measures"].values()
        return (-min(m["recall"] or 0 for m in both),sum(m["emissions"] for m in both),
                forecast.METHODS.index(p["method"]),-p["threshold"],p["persistence"])
    def winner(group):
        return min(group,key=order)["policy"] if group else forecast.NEVER
    return dict(selected=winner([t for t in attempts if t["eligible"]]),diagnostic=winner(attempts),
                best_by_method={m:winner([t for t in attempts if t["policy"]["method"]==m])
                                for m in forecast.METHODS},trials=attempts)


def load(root):
    evidence.verify(root/"fit",inputs(root))
    report=evidence.read(root/"fit/report.json")
    return report,forecast.load(root/"fit/challenger.pkl",report["sha256"])


def freeze(root):
    def build(stage):
        records=protocol.partition(root,protocol.DEV)
        if Counter(r["recipe"]["split"] for r in records)!={"train":240,"calibration":120,"selection":160}:
            raise ValueError("Incorrect development cohort")
        groups={k:[] for k in protocol.DEV}
        with ProcessPoolExecutor(max_workers=2,initializer=low_priority) as pool:
            for pair in pool.map(development,records,chunksize=4):
                groups[pair[0]["split"]].extend(pair)
        bundle=forecast.train(groups["train"],groups["calibration"])
        score_rows(bundle,groups["selection"])
        policy=select(groups["selection"])
        path=stage/"challenger.pkl"
        path.write_bytes(pickle.dumps(bundle,protocol=5))
        return dict(workloads=len(records),sha256=evidence.digest(path),policy=policy,authority=False,
                    metadata={k:v for k,v in bundle.items() if k not in ("model","calibrator")})
    report=evidence.publish(root/"fit",inputs(root),build)
    load(root)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    report=freeze(protocol.study(parser.parse_args().study))
    print(report["workloads"],report["policy"]["selected"],report["policy"]["diagnostic"])
