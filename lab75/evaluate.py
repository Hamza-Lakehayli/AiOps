"""Stream immutable matched cohorts. No raw order or message leaves the process."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json

from threadpoolctl import threadpool_limits

from lab7 import evidence,selection,truth,workloads
from lab7.metrics import indices,page_metrics
from lab7.replay import detector_inputs,simulate
from lab7.workloads import WARMUP
from ops7.rules import Condition,FAMILIES
from ops75 import detection,forecast
from . import fit,metrics,protocol,telemetry

BASE=workloads.study_path("pilot02")


def inputs(root):
    return dict(fit=evidence.verify(root/"fit",fit.inputs(root)),
                incumbent=evidence.verify(BASE/"fit",selection.inputs(BASE)),
                code=evidence.code("lab75.evaluate","lab75.metrics","ops75.detection","lab7.metrics",
                                   "lab7.evaluate","ops7.rules"),bootstrap=1000,seed=42,authority=False)


def incumbent(tape,run,stress):
    states={name:Condition() for name in FAMILIES}
    pages={name:[] for name in FAMILIES}
    exposure=Counter()
    for tick,items in detector_inputs(tape,run,stress):
        for name,(value,n) in items.items():
            item=states[name].update(name,tick,value,n)
            if tick<=WARMUP:
                continue
            if value is not None:
                exposure[name]+=5
            if item["state"]=="confirmed" and (item["confirmed"]==tick or not pages[name]
                                               or tick+fit.LAG-pages[name][-1]>=900):
                pages[name].append(tick+fit.LAG)
    return pages,exposure


def comparisons(tape,run,reference,bins,stress):
    pages,exposure=incumbent(tape,run,stress)
    new=detection.monitor(bins)
    results={}
    for family in FAMILIES:
        spans=[e for e in reference["episodes"] if e["family"]==family]
        view=new[family]
        current=page_metrics(spans,view["pages"],view["seconds"])
        current["visibility"]=view["visibility"]
        results[family]=dict(v7=page_metrics(spans,pages[family],exposure[family]),v75=current)
    return results


def _init(root):
    global legacy,challenger
    fit.low_priority()
    legacy=selection.load(BASE)
    challenger=fit.load(root)


def _batch(records):
    old_report,old_model=legacy
    new_report,bundle=challenger
    old_runs,new_runs,output=[],[],[]
    for record in records:
        tape=protocol.tape(record,protocol.HOLDOUT)
        run=simulate(tape)
        reference=truth.episodes(run.attempts,run.jobs(),0,run.end)
        raw=telemetry.collect(run)
        for stress in (False,True):
            old=selection.sample(tape,run,reference,stress)
            bins,loss=telemetry.deliver(raw,tape.recipe,stress)
            old_runs.append(old)
            new_runs.append(fit.example(record,old["events"],bins,stress))
            detection_stats=comparisons(tape,run,reference,bins,stress)
            output.append(dict(key=record["key"],split=tape.recipe.split,profile=tape.recipe.profile,
                               stress=stress,detection=detection_stats,loss=loss))
    with threadpool_limits(limits=1):
        selection.score_group(old_runs,old_model)
        fit.score_rows(bundle,new_runs)
    for row,old,new in zip(output,old_runs,new_runs,strict=True):
        policy=new_report["policy"]
        row["forecast"]=dict(v7=metrics.warnings(old,old_report["policy"]["selected"]),
                             v75=metrics.warnings(new,policy["selected"]))
        row["diagnostic"]=metrics.warnings(new,policy["diagnostic"])
        row["calibration"]=[(r["label"],r["scores"]["probability"]) for r in new["rows"]
                            if r["label"] is not None and r["scores"]["probability"] is not None]
        flagged=Counter()
        for r in new["rows"]:
            flagged.update(forecast.drift(r["features"],bundle["bands"]))
        row["drift"]=dict(flagged)
        row["scored"]=sum(r["features"] is not None for r in new["rows"])
        row["anomalies"]=sum(r["features"] is not None and r["features"]["age_mad"]>3 for r in new["rows"])
    return output


def summarize(rows,stress,base_rate):
    if len(rows)!=1600 or len({r["key"] for r in rows})!=1600 or any(r["stress"]!=stress for r in rows):
        raise ValueError("Missing or duplicate holdout")
    profiles=[r["profile"] for r in rows]
    drift,loss=Counter(),Counter()
    for row in rows:
        drift.update(row["drift"])
        loss.update(row["loss"])
    return dict(runs=len(rows),loss=dict(loss),drift=dict(drift),scored=sum(r["scored"] for r in rows),
                anomalies=sum(r["anomalies"] for r in rows),
                calibration=metrics.calibration([v for r in rows for v in r["calibration"]],base_rate),
                detection={name:metrics.paired([r["detection"][name] for r in rows],profiles,.6 if stress else .9)
                           for name in FAMILIES},
                forecast=metrics.paired([r["forecast"] for r in rows],profiles,0 if stress else .65),
                diagnostic=metrics.summary([r["diagnostic"] for r in rows],indices(profiles),.65))


def run(root):
    def build(stage):
        fit_report,_=fit.load(root)
        records=protocol.partition(root,protocol.HOLDOUT)
        results={}
        with ProcessPoolExecutor(max_workers=2,initializer=_init,initargs=(root,)) as pool, \
             (stage/"paired.jsonl").open("w",encoding="utf8",newline="\n") as sink:
            for split in ("test","shift"):
                group=[r for r in records if r["recipe"]["split"]==split]
                chunks=[group[i:i+16] for i in range(0,len(group),16)]
                rows=[r for batch in pool.map(_batch,chunks) for r in batch]
                for stress in (False,True):
                    key=split+("_stress" if stress else "")
                    current=[r for r in rows if r["stress"]==stress]
                    results[key]=summarize(current,stress,fit_report["metadata"]["train_rate"])
                    for row in current:
                        del row["calibration"]
                        sink.write(json.dumps(row,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")
                del rows,current
        policy=fit_report["policy"]["selected"]
        return dict(results=results,policy=policy,decision=metrics.verdict(results,policy),
                    independent_workloads=3200,paired_copies=3200,clock="virtual")
    return evidence.publish(root/"evaluation",inputs(root),build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    root=protocol.study(parser.parse_args().study)
    result=run(root)
    print(result["decision"],evidence.verify(root/"evaluation"))
