"""queueintel01: compare immutable offers, not historical intervention labels."""

import argparse
from collections import Counter,deque
from random import Random
from statistics import median

from lab7 import evidence
from ops7.profile import ROOT
from ops9.policy import Pressure,signal
from ops951.trend import estimate
from ops952.queues import QueueEvidence,SETUP


HOME = ROOT/"artifacts/demo/v952/queueintel01"
PUBLISHED = ROOT/"docs/evidence/v952-queueintel01.json"
FAMILIES = ("demand","slowdown","spike","stable","mixed","gap","unavailable")
METHODS = ("simple","robust","joint")
DEADLINE = 30
LEASE = 120


def inputs():
    return dict(code=evidence.code("ops952.queues","lab952.study","ops951.trend","ops9.policy",
                                   "ops86.agent","ops86.predictions"),
                plan=evidence.digest(ROOT/"docs/plans/v952-intelligence.md"),seeds=[95300,95339])


def workload(family,seed):
    rng = Random(seed)
    extra = rng.randint(3,5)
    onset = rng.randint(55,68)
    duration = 8 if family=="spike" else rng.randint(105,130)
    rows = []
    for second in range(1,301):
        pressure = onset<=second<onset+duration
        incoming = 10 if second<onset else 8
        throughput = 10
        if pressure and family!="stable":
            incoming = 10 if family=="slowdown" else 10+extra
            if family in ("slowdown","mixed"):
                throughput -= 3
            incoming += rng.randint(-1,1)
        visible = family!="gap" or not onset<=second<onset+100
        rows.append((incoming,throughput,visible,family!="unavailable"))
    return rows


def simulate(rows,arm="passive"):
    # Two seconds of work already queued. All arms include these tasks.
    queue = deque([0]*20)
    expected = 20+sum(row[0] for row in rows)
    finished = late = seconds = 0
    first_late = requested = started = None
    series = QueueEvidence()
    depths = deque(maxlen=12)
    observations = []
    incoming = completed = 0
    complete = True
    latest = False
    for t in range(1,len(rows)+expected+1):
        n,capacity,visible,available = rows[t-1] if t<=len(rows) else (0,10,True,False)
        queue.extend([t]*n)
        incoming += n
        complete &= visible
        if requested is not None and t==requested+SETUP:
            if available and visible and complete and latest and len(queue)>capacity:
                started = t
        active = (started is not None and t-started==seconds and seconds<LEASE and
                  visible and available and len(queue)>capacity)
        seconds += int(active)
        done = min(len(queue),capacity+6*active)
        completed += done
        for _ in range(done):
            age = t-queue.popleft()
            if age>DEADLINE:
                late += 1
                if first_late is None:
                    first_late = t
            finished += 1
        if t%5==0:
            latest = False
            if complete:
                depth = len(queue)
                age = t-queue[0] if queue else 0
                series.add(t,depth,age,dict(seconds=5,arrivals=incoming,completed=completed))
                depths.append((t,depth))
                joint = series.assess(t,DEADLINE)
                robust = estimate(depths,DEADLINE*10,t)
                simple = signal(Pressure(depth,age,incoming/5,completed/5))
                calls = dict(simple=simple,robust=robust["state"] in ("margin","late"),
                             joint=joint["state"]=="projected")
                if arm=="passive":
                    observations.append((t,calls,joint))
                else:
                    latest = incoming>completed and completed>0 and depth>0
                    if requested is None and calls[arm] and latest:
                        requested = t
            else:
                depths.clear()
                series.reset("gap",t)
            incoming = completed = 0
            complete = True
        if t>=len(rows) and not queue:
            break
    if finished!=expected or seconds>LEASE:
        raise ValueError("Incomplete accounting")
    return dict(completed=finished,late=late,requests=int(requested is not None),
                starts=int(started is not None),worker_s=seconds),first_late,observations


def evaluate(family):
    outcomes = {arm:Counter(completed=0,late=0,requests=0,starts=0,worker_s=0,unnecessary=0)
                for arm in ("passive",*METHODS)}
    warnings = {arm:Counter(useful=0,absent=0,false=0,late=0,censored=0) for arm in METHODS}
    margins = {arm:[] for arm in METHODS}
    diagnostics = Counter(detected=0,correct=0,wrong=0,abstained=0,delayed_trials=0)
    for seed in range(95300,95340):
        rows = workload(family,seed)
        passive,crossing,series = simulate(rows)
        outcomes["passive"].update(passive)
        diagnostics["delayed_trials"] += int(crossing is not None)
        first = next((r for _,_,r in series if "cause" in r),None)
        diagnostics["detected"] += int(first is not None)
        cause = first["cause"] if first else "unknown"
        target = "demand" if family in ("unavailable","gap") else family
        diagnostics["abstained" if cause=="unknown" else "correct" if cause==target else "wrong"] += 1
        for arm in METHODS:
            outcome,_,_ = simulate(rows,arm)
            outcomes[arm].update(outcome)
            outcomes[arm]["unnecessary"] += outcome["starts"] if not passive["late"] else 0
            at = next((t for t,calls,_ in series if calls[arm]),None)
            if at is None:
                status = "absent"
            elif crossing is None or crossing-at>180:
                status = "false"
            elif any(not row[2] for row in rows[at-1:crossing]):
                status = "censored"
            elif crossing-at<=SETUP:
                status = "late"
            else:
                status = "useful"
                margins[arm].append(crossing-at-SETUP)
            warnings[arm][status] += 1
    for arm,values in margins.items():
        warnings[arm]["median_margin_s"] = median(values) if values else None
    return dict(trials=40,diagnosis=dict(diagnostics),warnings=warnings,outcomes=outcomes)


def decide(results):
    gates = dict(safe=True,attribution=True,detection=True,lead=True,benefit=True)
    for name,row in results.items():
        d = row["diagnosis"]
        simple,joint = (row["outcomes"][arm] for arm in ("simple","joint"))
        if name in ("stable","spike","unavailable"):
            gates["safe"] &= joint["starts"]==0
        gates["attribution"] &= d["wrong"]==0
        if name in ("demand","slowdown","unavailable"):
            gates["detection"] &= d["detected"]>=36
            gates["lead"] &= row["warnings"]["joint"]["useful"]>=36
        if name in ("demand","slowdown","mixed"):
            diff = [joint[k]-simple[k] for k in ("late","worker_s")]
            gates["benefit"] &= max(diff)<=0 and min(diff)<0
    return dict(gates=gates,status="review_only" if all(gates.values()) else "hold",authority=False)


def build(_):
    results = {name:evaluate(name) for name in FAMILIES}
    return dict(synthetic=True,results=results,decision=decide(results))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command",choices=["run","verify"])
    args = parser.parse_args()
    if args.command=="run":
        print(evidence.publish(HOME,inputs(),build)["decision"])
    else:
        seal = evidence.verify(HOME,inputs())
        report = evidence.read(HOME/"report.json")
        if build(None)!=report or evidence.read(PUBLISHED)!=dict(seal=seal,report=report):
            raise ValueError("Sealed comparison changed")
        print(seal,report["decision"])
