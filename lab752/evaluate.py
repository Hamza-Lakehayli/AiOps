"""Evaluate paired alerting and short-term lead on identical held-out observations."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json

from lab7 import evidence,truth
from lab7.replay import simulate
from lab7.workloads import END,WARMUP
from lab75 import fit,telemetry
from lab751.metrics import match_pages
from ops7.rules import FAMILIES
from ops75.features import snapshots
from ops752.alerts import Router
from ops752.forecast import SHORT,ShortWarnings
from . import metrics,mitigation,protocol,scoring


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol",protocol.inputs()),
                code=evidence.code("lab752.evaluate","lab752.metrics","lab752.scoring","lab752.mitigation",
                                   "lab751.metrics","lab75.metrics","lab7.metrics","lab7.selection",
                                   "ops75.features","ops7.windows"),
                draws=1000,seed=42,authority=False)


def observe(rows,spans):
    router=Router()
    short=ShortWarnings()
    pages={arm:{f:[] for f in FAMILIES} for arm in metrics.ARMS}
    events={arm:{f:Counter() for f in FAMILIES} for arm in metrics.ARMS}
    exposure=Counter()
    services=Counter()
    notices={k:[] for k in scoring.HORIZONS}
    usable=[]
    updates=0
    for row in rows:
        decisions=router.step(row)
        published=row.end+fit.LAG
        short_result=short.step(row,decisions["fulfilment_delay"],published)
        if row.end<=WARMUP:
            continue
        gateway=False
        for name,d in decisions.items():
            if d["value"] is not None:
                exposure[name]+=5
                if name=="fulfilment_delay":
                    services["fulfilment"]+=5
                else:
                    gateway=True
            if d["event"]=="initial" or d["baseline_event"]=="initial":
                if d["event"]!=d["baseline_event"] or not (d["page"] and d["baseline_page"]):
                    raise ValueError("Changed initial page")
            for arm,prefix in (("v751","baseline_"),("v752","")):
                event=d[prefix+"event"]
                if event:
                    events[arm][name][event]+=1
                if d[prefix+"page"]:
                    pages[arm][name].append(published)
        if gateway:
            services["gateway"]+=5
        if short_result["usable"] and published<=END:
            usable.append(published)
            if short_result["event"]:
                band=short_result["band"]
                notices[band].append((published,band))
                if short_result["event"]=="warning":
                    notices["short"].append((published,band))
                else:
                    updates+=1
    detection={}
    for family in FAMILIES:
        detection[family]={arm:match_pages(spans[family],pages[arm][family],exposure[family],events[arm][family])
                           for arm in metrics.ARMS}
    delay_pages=pages["v752"]["fulfilment_delay"]
    return detection,services,notices,usable,updates,delay_pages[0] if delay_pages else None


def setup():
    global policy,bundle
    fit.low_priority()
    trained,bundle=fit.load(protocol.BASE)
    policy=trained["policy"]["selected"]
    if policy!=dict(method="probability",threshold=.8,persistence=2):
        raise ValueError("Expected the original V7.5 forecasting rule")


def batch(records):
    output=[]
    samples=[]
    contexts=[]
    for record in records:
        tape=protocol.tape(record)
        run=simulate(tape)
        witness=truth.episodes(run.attempts,run.jobs(),0,END)
        spans={name:[s for s in witness["episodes"] if s["family"]==name] for name in FAMILIES}
        events=spans["fulfilment_delay"]
        raw=telemetry.collect(run)
        for stress in (False,True):
            rows,loss=telemetry.deliver(raw,tape.recipe,stress)
            detection,coverage,notices,usable,updates,page=observe(rows,spans)
            effect=mitigation.compare(tape,run,events,page,notices["short"])
            samples.append(dict(rows=snapshots(rows),events=events))
            contexts.append((notices,usable,updates))
            output.append(dict(key=record["key"],profile=tape.recipe.profile,stress=stress,
                               detection=detection,coverage=coverage,loss=loss,mitigation=effect))
    fit.score_rows(bundle,samples)
    for item,sample,(notices,usable,updates) in zip(output,samples,contexts,strict=True):
        notices["early"]=[(t,"early") for t in fit.publications(sample,policy) if t<=END]
        opportunities={k:usable for k in (*SHORT,"short")}
        opportunities["early"]=[r["tick"]+fit.LAG for r in sample["rows"]
                                if r["features"] and r["tick"]+fit.LAG<=END]
        item["forecasts"]=scoring.summarize(sample["events"],notices,opportunities,END)
        item["forecasts"]["combined"]["urgency_updates"]=updates
    return output


def check_batch(records,rows):
    expected=[(r["key"],r["recipe"]["profile"],s) for r in records for s in (False,True)]
    if [(row["key"],row["profile"],row["stress"]) for row in rows]!=expected:
        raise ValueError("Incomplete or unmatched cohort")


def run(root,workers=2):
    provenance=inputs(root)
    def build(stage):
        inventory=evidence.read(root/"protocol/report.json")["records"]
        if inventory!=list(protocol.records()):
            raise ValueError("Unexpected holdout manifest")
        checkpoints=root/"checkpoints"/evidence.fingerprint(provenance)
        checkpoints.mkdir(parents=True,exist_ok=True)
        results={}
        with ProcessPoolExecutor(max_workers=workers,initializer=setup) as pool, \
                (stage/"paired.jsonl").open("w",encoding="utf-8",newline="\n") as stream:
            for regime in protocol.REGIMES:
                records=[r for r in inventory if r["recipe"]["split"]==regime]
                chunks=[records[i:i+16] for i in range(0,len(records),16)]
                paths=[checkpoints/f"{regime}-{i:03d}.json" for i in range(len(chunks))]
                jobs=iter(pool.map(batch,[part for part,path in zip(chunks,paths) if not path.exists()]))
                data=[]
                for part,path in zip(chunks,paths,strict=True):
                    if path.exists():
                        saved=evidence.read(path)
                        rows=saved["rows"]
                        if saved["digest"]!=evidence.fingerprint([provenance,rows]):
                            raise ValueError("Changed checkpoint")
                    else:
                        rows=next(jobs)
                        tmp=path.with_suffix(".tmp")
                        tmp.write_bytes(json.dumps(dict(rows=rows,digest=evidence.fingerprint([provenance,rows])),
                                                   separators=(",",":"),allow_nan=False).encode())
                        tmp.replace(path)
                    check_batch(part,rows)
                    for row in rows:
                        stream.write(json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")
                    data.extend(rows)
                for stress in (False,True):
                    name=regime+("_stress" if stress else "")
                    results[name]=metrics.group([r for r in data if r["stress"]==stress],stress)
                print("Paired",regime,len(records),flush=True)
        return dict(workloads=len(inventory),stress_copies=len(inventory),clock="virtual",results=results,
                    decision=metrics.decision(results))
    return evidence.publish(root/"evaluation",provenance,build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    parser.add_argument("--workers",type=int,choices=[1,2,3],default=2)
    args=parser.parse_args()
    root=protocol.study(args.study)
    print(run(root,args.workers)["decision"],evidence.verify(root/"evaluation"))
