"""Matched holdouts using the same causal evidence and lag for both routers."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json

from lab7 import evidence,truth
from lab7.replay import simulate
from lab7.workloads import END,WARMUP
from lab75 import fit,telemetry
from lab75.metrics import warnings
from ops7.rules import FAMILIES
from ops75 import detection,forecast
from ops751.alerts import Alerts
from . import ablation,metrics,protocol
from .live import BASE,study


def inputs(root):
    return dict(ablation=evidence.verify(root/"ablation",ablation.inputs(root)),
                code=evidence.code("lab751.evaluate","lab751.metrics","lab75.metrics","lab7.metrics",
                                   "lab7.selection","ops75.features","ops751.alerts"),authority=False)


def detect(rows,reference):
    original=detection.Detector()
    revised=Alerts()
    arms=("v75","v751")
    pages={a:{name:[] for name in FAMILIES} for a in arms}
    observed={a:Counter() for a in arms}
    exposure={a:Counter() for a in arms}
    events={name:Counter() for name in FAMILIES}
    for row in rows:
        old=original.update(row)
        new=revised.update(row)
        if row.end<=WARMUP:
            continue
        pub=row.end+fit.LAG
        for arm,decisions in (("v75",old),("v751",new.values())):
            services=set()
            for item in decisions:
                name=item["family"]
                if item["value"] is not None:
                    observed[arm][name]+=5
                    services.add("fulfilment" if name=="fulfilment_delay" else "gateway")
                emitted=pages[arm][name]
                if arm=="v75":
                    if item["state"]=="confirmed" and (item["confirmed"]==row.end or not emitted or pub-emitted[-1]>=900):
                        emitted.append(pub)
                else:
                    if item["event"]:
                        events[name][item["event"]]+=1
                    if item["page"]:
                        emitted.append(pub)
            for service in services:
                exposure[arm][service]+=5
    output={}
    for name in FAMILIES:
        spans=[e for e in reference["episodes"] if e["family"]==name]
        output[name]={arm:metrics.match_pages(spans,pages[arm][name],observed[arm][name],
                                              events[name] if arm=="v751" else {}) for arm in arms}
    return output,exposure


def setup(root):
    global models,policy,margin
    fit.low_priority()
    report,variants=ablation.load(root)
    policy=report["policy"]
    margin=report["matched_margin"]
    models={"full":fit.load(BASE)[1],**variants}


def batch(records):
    runs,answers=[],[]
    for record in records:
        tape=protocol.tape(record)
        run=simulate(tape)
        witness=truth.episodes(run.attempts,run.jobs(),0,END)
        spans=[e for e in witness["episodes"] if e["family"]=="fulfilment_delay"]
        raw=telemetry.collect(run)
        for stress in (False,True):
            rows,loss=telemetry.deliver(raw,tape.recipe,stress)
            stats,coverage=detect(rows,witness)
            runs.append(fit.example(record,spans,rows,stress))
            answers.append(dict(key=record["key"],profile=tape.recipe.profile,stress=stress,
                                detection=stats,coverage=coverage,loss=loss,forecasts={}))
    flat=[r for run in runs for r in run["rows"]]
    for variant,model in models.items():
        x=[ablation.masked(row["features"],variant) for row in flat]
        for row,scores in zip(flat,forecast.score(model,x),strict=True):
            row["scores"]=scores
        for sample,out in zip(runs,answers,strict=True):
            out["forecasts"][variant]=warnings(sample,policy)
            if variant=="full" and margin:
                out["forecasts"]["raw_margin"]=warnings(sample,margin)
                if fit.publications(sample,policy)!=fit.publications(sample,margin):
                    raise ValueError("Decisions differ at equivalent margin")
    return answers


def check_batch(records,rows):
    expected=[(r["key"],s) for r in records for s in (False,True)]
    if [(r["key"],r["stress"]) for r in rows]!=expected:
        raise ValueError("Incomplete matched batch")


def run(root,workers=2):
    provenance=inputs(root)
    def build(stage):
        records=evidence.read(root/"protocol/report.json")["records"]
        if records!=list(protocol.records()):
            raise ValueError("Unexpected cohort inventory")
        results={}
        checkpoints=root/"checkpoints"/evidence.fingerprint(provenance)
        checkpoints.mkdir(parents=True,exist_ok=True)
        with ProcessPoolExecutor(max_workers=workers,initializer=setup,initargs=(root,)) as pool, \
             (stage/"paired.jsonl").open("w",encoding="utf-8",newline="\n") as stream:
            for regime in protocol.REGIMES:
                items=[r for r in records if r["recipe"]["split"]==regime]
                parts=[items[i:i+16] for i in range(0,len(items),16)]
                outputs=[checkpoints/f"{regime}-{i:03d}.json" for i in range(len(parts))]
                jobs=iter(pool.map(batch,[part for part,path in zip(parts,outputs) if not path.exists()]))
                data=[]
                for part,path in zip(parts,outputs,strict=True):
                    if path.exists():
                        saved=evidence.read(path)
                        rows=saved["rows"]
                        if saved["digest"]!=evidence.fingerprint([provenance,rows]):
                            raise ValueError("Checkpoint digest mismatch")
                    else:
                        rows=next(jobs)
                        temp=path.with_suffix(".tmp")
                        temp.write_bytes(json.dumps(dict(rows=rows,digest=evidence.fingerprint([provenance,rows])),
                                                   separators=(",",":"),allow_nan=False).encode())
                        temp.replace(path)
                    check_batch(part,rows)
                    for row in rows:
                        stream.write(json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")
                    data.extend(rows)
                for stress in (False,True):
                    name=regime+("_stress" if stress else "")
                    results[name]=metrics.group([r for r in data if r["stress"]==stress],stress)
                print("Reconciled",regime,len(items),flush=True)
        return dict(results=results,decision=metrics.decision(results),workloads=len(records),
                    clock="virtual",stress_copies=len(records))
    return evidence.publish(root/"evaluation",provenance,build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    parser.add_argument("--workers",type=int,choices=(1,2,3),default=2)
    args=parser.parse_args()
    root=study(args.study)
    report=run(root,args.workers)
    print(report["decision"],evidence.verify(root/"evaluation"))
