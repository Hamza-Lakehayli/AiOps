"""Run a fresh disposable pair or the pre-registered sixty-pair holdout."""

import argparse
import json
from pathlib import Path
from random import SystemRandom
from tempfile import TemporaryDirectory
import time
from uuid import uuid4

from .respond import Protection
from .score import FAMILIES,CONTROLS,interruption_control,score,summary
from .stack import ROOT,pair
from .workload import measure


OUTPUT = ROOT/"artifacts/demo/thesis"


def matrix():
    rows = [(f,s) for f in FAMILIES for s in range(5100,5110)]
    rows.extend((f,s) for f in CONTROLS for s in range(5200,5205))
    rng = SystemRandom()
    rng.shuffle(rows)
    slots = {family:rng.randrange(2) for family in FAMILIES+CONTROLS}
    schedule = []
    for family,seed in rows:
        schedule.append(dict(family=family,seed=seed,slot=slots[family]))
        slots[family] = 1-slots[family]
    return schedule


def workload(family):
    if family=="queue":
        return "queue",[i/2 for i in range(210)],238
    if family in ("memory","scratch","missing","unavailable"):
        return family if family in FAMILIES else "memory",[i/2 for i in range(240)],185
    if family=="spike":
        return "healthy",sorted([*range(40),*(12+i/5+.1 for i in range(30))]),105
    if family=="shift":
        return "healthy",[i/3 for i in range(135)],110
    if family not in CONTROLS:
        raise ValueError("Unknown family")
    return "healthy",list(range(30)),95


def write(path,value):
    with path.open("x",encoding="utf8",newline="\n") as stream:
        json.dump(value,stream,ensure_ascii=False,allow_nan=False)
        stream.write("\n")


def exercise(family,seed,folder,slot=None,*,publish=None,stop=None,home=None):
    mode,times,duration = workload(family)
    folder.mkdir(parents=True,exist_ok=False)
    row = dict(family=family,seed=seed,attempt=folder.name)
    write(folder/"offer.json",dict(**row,mode=mode,times=times,duration=duration))
    try:
        with TemporaryDirectory() as tmp,pair(mode) as (arms,random_slot):
            protected = random_slot if slot is None else slot
            row["slot"] = protected
            control = Protection(home or Path(tmp),arms,protected,enabled=family!="unavailable")
            def callback(run,i,arm,t,frame,proc):
                # The live witness can inspect a receipt, the controller cannot.
                telemetry = {k:v for k,v in frame.items() if k not in ("latest","accepted_orders")}
                telemetry["accepted"] = frame["accepted_orders"]
                if stop and stop.is_set():
                    control.stop()
                    raise InterruptedError("operator stop")
                if family=="interruption" and t==12:
                    # A deliberate stop is only a negative control. Never a crash.
                    arm.compose("stop","--timeout","2","worker")
                elif family=="missing" and 24<=t<=112:
                    control.targets[i].watch.invalidate()
                    control.targets[i].reserve = None
                else:
                    control(run,i,arm,t,telemetry,proc)
                if publish:
                    publish(run,i,arm.identity,protected,frame,control)
            run,records = measure(arms,seed,times,duration,callback)
            row.update(uid=run.uid,utc=run.utc)
            records[protected]["action"] = control.action
            if family=="interruption":
                for r in records:
                    r["operator_stop"]=True
            evidence = dict(run=run.uid,utc=run.utc,records=records,history=control.history,
                            warnings=[target.watch.events+target.timeline for target in control.targets])
            write(folder/"witness.json",evidence)
            keys = [a.env["SIGNING"] for a in arms]
            if family=="interruption":
                row["interruption"] = [dict(exit_at=r["exit_at"],loss=r["lost_progress"]) for r in records]
                row["score"] = interruption_control(run,records,keys,protected)
            else:
                row["score"] = score(run,records,keys,protected,family)
    except (Exception,KeyboardInterrupt) as exc:
        row.pop("score",None)
        row["invalid"] = type(exc).__name__
        if "slot" not in row or isinstance(exc,RuntimeError) and (
                "isolation" in str(exc) or "Trial command" in str(exc) or "services remain" in str(exc)):
            row["invalid"] = "isolation"
        if isinstance(exc,ValueError) and str(exc) in ("different offer or invalid elapsed time","invalid signature",
                "missing acceptance receipt","report without completion receipt","invalid run or process continuity",
                "unmatched receipt","cross-target action",
                "incorrect output","duplicate or unordered receipt","missing completion or inconsistent liveness"):
            row["invalid"] = str(exc)
        if isinstance(exc,KeyboardInterrupt):
            write(folder/"result.json",row)
            raise
    write(folder/"result.json",row)
    return row


def campaign():
    folder = OUTPUT/("campaign-"+uuid4().hex)
    folder.mkdir(parents=True)
    schedule = matrix()
    write(folder/"schedule.json",schedule)
    rows = []
    for index,task in enumerate(schedule):
        row = exercise(**task,folder=folder/str(index))
        rows.append(row)
        print(index+1,row["family"],row["seed"],row.get("invalid") or row["score"]["result"],flush=True)
        if row.get("invalid") in ("PermissionError","FileNotFoundError","TimeoutExpired","isolation"):
            for i,remaining in enumerate(schedule[index+1:],index+1):
                rows.append(dict(**remaining,attempt=str(i),invalid="not_started_isolation_or_runtime"))
            break
    result = summary(rows)
    write(folder/"summary.json",dict(result,rows=rows))
    print(folder.name,json.dumps(result))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--campaign",action="store_true")
    modes.add_argument("--live",action="store_true")
    parser.add_argument("--family",choices=(*FAMILIES,"healthy"))
    parser.add_argument("--seed",type=int)
    args = parser.parse_args()
    if args.campaign:
        campaign()
    elif args.family and args.seed is not None and 0<=args.seed<=2**31-1:
        print(json.dumps(exercise(args.family,args.seed,OUTPUT/uuid4().hex)))
    else:
        parser.error("Choose --family and a nonnegative 31-bit --seed")
