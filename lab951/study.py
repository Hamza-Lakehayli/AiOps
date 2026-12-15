"""forecast01 — offline prefix scoring and bounded counterfactual FIFO trials."""

import argparse
from collections import deque
from random import Random
from statistics import median

from lab7 import evidence
from ops7.profile import ROOT
from ops86.agent import projection
from ops9.policy import Pressure,signal
from ops951.trend import estimate,SETUP


PROFILES = ("ramp","plateau","reversal","drift","jump","sparse","gap")
LOADS = ("gradual","burst","benign","unavailable")
ARMS = ("passive","simple","robust")
STUDY = ROOT/"artifacts/demo/v951/forecast01"
PUBLISHED = ROOT/"docs/evidence/v951-forecast01.json"
LEASE = 120
DEADLINE = 30


def inputs():
    return dict(code=evidence.code("lab951.study","ops951.trend","ops86.agent","ops86.predictions",
                                   "ops9.policy","ops86.forecasts"),
                protocol=evidence.digest(ROOT/"docs/plans/v951-prediction.md"),
                prediction=[95100,95129],prevention=[95200,95229])


def tape(profile,seed):
    rng = Random(seed)
    rate = rng.uniform(.33,.47)
    for t in range(0,181,2):
        v = 48+rate*t
        if profile=="plateau":
            v = min(v,79)
        elif profile=="reversal":
            v = 48+rate*min(t,120-t)
        elif profile=="drift":
            v = 48+t*.13
        elif profile=="jump":
            v = 48 if t<90 else 95
        visible = not (profile=="gap" and 76<=t<=130 or profile=="sparse" and t%14)
        yield t,min(99,max(0,v+rng.uniform(-1.3,1.3))),visible


def publications(rows,robust):
    points = deque()
    active = False
    for t,value,visible in rows:
        if visible:
            points.append((t,value))
        while points and points[0][0]<t-60:
            points.popleft()
        if robust:
            current = estimate(points,90,t)["state"] in ("margin","late")
        else:
            current = bool(projection(points,"cpu",90,t))
        if current and not active:
            yield t
        active = current


def score(rows,times):
    crossing = next((t for t,v,_ in rows if v>=90),None)
    visible = [t for t,_,seen in rows if seen]
    result = dict(crossings=int(crossing is not None),useful=0,false=0,late=0,repeated=0,censored=0)
    margin = None
    for t in times:
        end = crossing if crossing is not None else rows[-1][0]
        path = [t,*[s for s in visible if t<s<end],end]
        if crossing is not None and t>=crossing:
            result["late"] += 1
        elif any(b-a>10 for a,b in zip(path,path[1:])) or crossing is not None and end not in visible:
            result["censored"] += 1
        elif crossing is None:
            result["false"] += 1
        elif result["useful"]:
            result["repeated"] += 1
        elif end-t<=SETUP:
            result["late"] += 1
        else:
            result["useful"] = 1
            margin = end-t-SETUP
    result["missed"] = result["crossings"]-result["useful"]
    return result,margin


def forecasts(profile,robust):
    totals,margins = {},[]
    for seed in range(95100,95130):
        rows = list(tape(profile,seed))
        counts,margin = score(rows,list(publications(rows,robust)))
        if margin is not None:
            margins.append(margin)
        for key,value in counts.items():
            totals[key] = totals.get(key,0)+value
    return dict(totals,median_margin_s=median(margins) if margins else None,trials=30)


def arrivals(load,seed):
    rng = Random(seed)
    for t in range(240):
        extra = 0
        if load in ("gradual","unavailable"):
            extra = min(6,max(0,(t-20)//16))
        elif load=="burst" and 60<=t<150:
            extra = 7
        elif load=="benign" and 60<=t<72:
            extra = 7
        yield 8+extra+rng.randint(-1,1)


def simulate(offers,arm,available):
    queue = deque()
    points = deque(maxlen=61)
    requested = start = None
    done = late = seconds = 0
    for t in range(len(offers)+sum(offers)//10+2):
        incoming = offers[t] if t<len(offers) else 0
        queue.extend([t]*incoming)
        depth = len(queue)
        age = t-queue[0] if queue else 0
        points.append((t,depth))
        if requested is None and arm!="passive":
            if arm=="simple":
                ask = signal(Pressure(depth,age,incoming,10))
            else:
                forecast = estimate(points,10*DEADLINE,t)
                ask = forecast["state"]=="margin" and forecast["eta_s"]<=90
            if ask:
                requested = t
        if requested is not None and t==requested+SETUP and available and depth>10 and incoming>10:
            start = t
        assist = start is not None and seconds==t-start and seconds<LEASE and depth>10
        seconds += int(assist)
        for _ in range(min(depth,10+6*assist)):
            late += int(t-queue.popleft()>DEADLINE)
            done += 1
        if t>=len(offers) and not queue:
            break
    if done!=sum(offers) or seconds>LEASE or not available and seconds:
        raise ValueError("Invalid FIFO accounting")
    return dict(completed=done,late=late,requests=int(requested is not None),
                starts=int(start is not None),worker_s=seconds)


def prevention(load):
    totals = {arm:dict(unnecessary=0) for arm in ARMS}
    for seed in range(95200,95230):
        offers = list(arrivals(load,seed))
        results = {arm:simulate(offers,arm,load!="unavailable") for arm in ARMS}
        for arm,row in results.items():
            for key,v in row.items():
                totals[arm][key] = totals[arm].get(key,0)+v
            totals[arm]["unnecessary"] += row["starts"] if not results["passive"]["late"] else 0
    return totals


def decision(pred,queue):
    controls = ("plateau","reversal","drift")
    def noise(arm):
        return sum(pred[k][arm]["false"] for k in controls)
    gates = dict(ramp=pred["ramp"]["robust"]["useful"]>=pred["ramp"]["linear"]["useful"],
                 less_noise=noise("robust")<noise("linear"),
                 bounded=all(pred[k]["robust"]["false"]<=1 for k in controls),
                 fewer_late=all(queue[k]["robust"]["late"]<queue[k]["simple"]["late"]
                                for k in ("gradual","burst")),
                 abstention=all(queue[k]["robust"]["starts"]==0 for k in ("benign","unavailable")))
    return dict(gates=gates,status="review_only" if all(gates.values()) else "hold",authority=False)


def build(_):
    pred = {k:dict(linear=forecasts(k,False),robust=forecasts(k,True)) for k in PROFILES}
    queue = {k:prevention(k) for k in LOADS}
    return dict(synthetic=True,forecast=pred,queue=queue,decision=decision(pred,queue))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command",choices=["run","verify"])
    args = parser.parse_args()
    if args.command=="run":
        print(evidence.publish(STUDY,inputs(),build)["decision"])
    else:
        seal = evidence.verify(STUDY,inputs())
        report = evidence.read(STUDY/"report.json")
        if evidence.read(PUBLISHED)!=dict(seal=seal,report=report) or build(None)!=report:
            raise ValueError("Published study mismatch")
        print(seal,report["decision"])
