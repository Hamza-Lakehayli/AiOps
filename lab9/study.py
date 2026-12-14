"""Sealed V9 development and matched holdout. Simulation only, no service calls."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from math import sin
from random import Random
import re
from statistics import mean

from lab7 import evidence, truth, workloads
from lab7.replay import simulate
from lab752.mitigation import _service
from lab754.recovery import serve, stable_stop
from ops7.profile import ROOT
from ops9.policy import Pressure, select, signal

PROFILES = ("normal","transient","surge","cpu","memory","pool","network","retries","cascade",
            "disk","dependency","release")
SHAPES = ("progressive","shock")
ARMS = ("passive","reactive","fixed","delayed","staged","feedback")
END = workloads.END


@dataclass(frozen=True)
class Load(workloads.Recipe):
    variant: str
    severity: float
    duration: int

    def stress(self, t):
        age = t-self.start
        if not 0<=age<self.duration or self.profile=="normal":
            return 0.
        if self.split=="shock":
            return 0. if 305<=age<375 else self.severity
        return self.severity*min(1,age/min(510,self.duration*.6))

    def rate(self,t):
        return 1.18+.12*sin(t/33)+self.stress(t)*{"surge":2.25,"cascade":1.15,"retries":1.65}.get(self.profile,0)

    def service_time(self,t):
        pressure = self.stress(t)
        extra = {"cpu":1.25+.15*sin(t/12),"memory":1.6*pressure,"pool":1.15,"network":.72,
                 "cascade":.65,"disk":1.65 if int(t//40)%3 else .35,"dependency":1.35,
                 "release":.95,"transient":1.2}.get(self.profile,0)
        return .5+pressure*extra


def records(training):
    seed = 9_000_000 if training else 9_100_000
    for split in SHAPES:
        for profile in PROFILES:
            variants = ("base",) if profile=="normal" else ("base","brief","self_clear")
            for variant in variants:
                for i in range(8 if training else 16):
                    rng = workloads.stream(seed,"shape")
                    duration = rng.randint(780,980)
                    if variant=="brief":
                        duration = rng.randint(15,45)
                    elif variant=="self_clear" or profile=="transient":
                        duration = rng.randint(75,165)
                    yield asdict(Load(split,profile,i,seed,rng.randint(1540,2240),
                                      workloads.stream(seed,"reserve").randrange(10)!=0,variant,
                                      rng.uniform(.9,1.1),duration))
                    seed += 1


def make_tape(raw):
    load = Load(**raw)
    rng = workloads.stream(load.seed,"offers")
    offers = []
    t = .25
    while t<4000:
        at = round(t+rng.uniform(-.08,.08),6)
        ms,code = rng.randint(55,170),201
        pressure = load.stress(at)
        if pressure:
            if load.profile in ("dependency","network"):
                ms += int(1200*pressure)
            if load.profile in ("retries","cascade","pool","dependency","release") and len(offers)%6==0:
                code = 503
        offers.append((at,ms,code))
        t += 1/load.rate(t)
    return workloads.Tape(load,tuple(offers),workloads.signature([raw,offers]))


def observe(run,blind):
    """Visible counts and oldest uncompleted job as of each publication."""
    arrivals, finishes = run.arrivals,sorted(run.finishes)
    previous = None
    rising = delayed = 0
    first = reactive = None
    oldest = 0
    for t in range(900,END-600,5):
        if t in blind:
            previous = None
            rising = delayed = 0
            continue
        admitted,done = bisect_left(arrivals,t),bisect_left(finishes,t)
        while oldest<admitted and run.finishes[oldest]<t:
            oldest += 1
        age = t-arrivals[oldest] if oldest<admitted else 0.
        if previous is not None:
            start,a,b = previous
            point = Pressure(admitted-done,age,(admitted-a)/(t-start),(done-b)/(t-start))
            rising = rising+1 if signal(point) else 0
            delayed = delayed+1 if age>120 else 0
            if rising>=3 and first is None:
                first = t,point
            if delayed>=13 and reactive is None:
                reactive = t
            if first and reactive:
                break
        previous = t,admitted,done
    return first,reactive


def score(tape,base,run,start):
    receipts = _service(tape,run,base,start)
    if receipts["completed"]!=len(base.keys):
        raise ValueError("Incomplete receipt reconciliation")
    # Only worker deadlines are scored; no gateway latency contributes to that label.
    spans = [e for e in truth.episodes([],run.jobs(),0,END)["episodes"]
             if e["family"]=="fulfilment_delay"]
    return dict(episodes=len(spans),late=sum(b-a>120 for a,b in zip(run.arrivals,run.finishes,strict=True)),
                confirmed=spans[0]["confirmed"] if spans else None,
                recovered=spans[0]["recovered"] if spans else None,completed=receipts["completed"])


def paired(tape,base,reference,blind):
    early,reactive = observe(base,blind)
    opening,point = early or (None,None)
    result = {}
    cache = {None:reference}
    for arm in ARMS:
        trigger = None if arm=="passive" else reactive if arm=="reactive" else opening
        start = None if trigger is None else trigger+(120 if arm=="delayed" else 30)
        plan = (480,120) if arm=="staged" else (600,0) if arm=="feedback" else (300,0)
        reason = "none"
        if start is not None:
            plan = tuple(min(d,END-start) for d in plan)
            if not tape.recipe.reserve_available:
                reason = "unavailable"
            else:
                reason = "expiry"
                run,primary = serve(tape.recipe,base,start,plan)
                if arm in ("feedback","staged"):
                    stop = stable_stop(run,primary,start,plan,blind)
                    if stop < start+plan[0]:
                        plan = stop-start,plan[1]
                        shorter,_ = serve(tape.recipe,base,start,plan)
                        if any(a!=b and min(a,b)<stop for a,b in zip(run.finishes,shorter.finishes,strict=True)):
                            raise ValueError("Release changed prior receipts")
                        run, reason = shorter,"stable"
                if (start,plan) not in cache:
                    cache[start,plan] = score(tape,base,run,start)
        actual = cache[None if reason in ("none","unavailable") else (start,plan)]
        elapsed = None
        if reference["episodes"]:
            elapsed = 0 if not actual["episodes"] else min(600,max(0,(actual["recovered"] or END)-reference["confirmed"]))
        conditional = min(600,(actual["recovered"] or END)-actual["confirmed"]) if actual["episodes"] else None
        result[arm] = dict(**actual,start=start,reason=reason,setup=30 if trigger is not None else 0,
                           cost=sum(plan) if start is not None else 0,elapsed=elapsed,conditional=conditional,
                           extra=max(0,actual["episodes"]-reference["episodes"]),
                           prevented=int(bool(reference["episodes"]) and not actual["episodes"]))
    return point,result


def trials(manifest,model=None):
    for raw in manifest:
        tape = make_tape(raw)
        base = simulate(tape)
        reference = score(tape,base,base,None)
        if reference["confirmed"] and reference["confirmed"]>END-600:
            raise ValueError("Censored comparison")
        for impaired in (False,True):
            blind = set(range(900,END,85)) | set(range(1950,2130,5)) if impaired else set()
            point,arms = paired(tape,base,reference,blind)
            choice = select(model,point) if model is not None and point else "passive"
            if model is not None:
                arms["challenger"] = arms[choice]
            yield dict(seed=raw["seed"],tape=tape.digest,profile=raw["profile"],variant=raw["variant"],
                       regime=raw["split"]+("_impaired" if impaired else ""),choice=choice,
                       band=point.band if point else None,arms=arms)


def batch(args):
    return list(trials(*args))


def collect(manifest,model=None):
    batches = [(manifest[i:i+8],model) for i in range(0,len(manifest),8)]
    with ProcessPoolExecutor(max_workers=4) as pool:
        return [row for part in pool.map(batch,batches) for row in part]


def fit(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["band"] and not row["regime"].endswith("_impaired"):
            groups[row["band"]].append(row["arms"])
    result = {}
    for band,pairs in groups.items():
        def loss(item):
            return 5000*item["extra"]+item["late"]+item["cost"]*.03+item["setup"]*.03
        scores = {k:round(mean(loss(pair[k]) for pair in pairs),4)
                  for k in ("passive","fixed","delayed","staged","feedback")}
        result[band] = dict(pairs=len(pairs),choice=min(scores,key=scores.get),loss=scores)
    return result


def bounds(rows):
    rng = Random(42)
    strata = defaultdict(list)
    for row in rows:
        arms = row["arms"]
        strata[row["profile"],row["variant"]].append(
            (arms["passive"]["episodes"]-arms["challenger"]["episodes"],arms["passive"]["episodes"]))
    ratios = []
    for _ in range(1000):
        sample = [rng.choice(group) for group in strata.values() for _ in group]
        denom = sum(n for _,n in sample)
        if denom:
            ratios.append(sum(d for d,_ in sample)/denom)
    ratios.sort()
    return [round(ratios[24],5),round(ratios[974],5)] if len(ratios)==1000 else None


def summarize(rows,full=True):
    summary = {}
    for arm in (*ARMS,"challenger"):
        group = [x["arms"][arm] for x in rows]
        totals = {k:sum(r[k] for r in group) for k in
                  ("episodes","late","prevented","extra","cost","setup","completed")}
        for key in ("elapsed","conditional"):
            times = [r[key] for r in group if r[key] is not None]
            totals[key] = round(mean(times),2) if times else None
        totals.update(starts=sum(r["start"] is not None for r in group),
                      unavailable=sum(r["reason"]=="unavailable" for r in group),
                      stable=sum(r["reason"]=="stable" for r in group),
                      recurrence=sum(max(0,r["episodes"]-1) for r in group))
        summary[arm] = totals
    if not full:
        return summary
    baseline,candidate = summary["passive"],summary["challenger"]
    gain = 1-candidate["elapsed"]/baseline["elapsed"] if baseline["elapsed"] else 0
    ci = bounds(rows)
    positive = sum(bool(x["arms"]["passive"]["episodes"]) for x in rows)
    failures = [k for k,ok in (("support",positive>=50),("net_prevention",ci and ci[0]>0),
                 ("recovery",gain>=.3),("additional_episodes",not candidate["extra"]),
                 ("late_jobs",candidate["late"]<=min(summary["fixed"]["late"],summary["staged"]["late"])))
                if not ok]
    return dict(pairs=len(rows),positive=positive,arms=summary,gain=round(gain,5),net_95=ci,failures=failures,
                choices=dict(Counter(r["choice"] for r in rows)),
                profiles={p:summarize([r for r in rows if r["profile"]==p],False) for p in PROFILES})


def inputs():
    return dict(plan=evidence.digest(ROOT/"docs/plans/v9-adaptive-prevention.md"),
                code=evidence.code("lab9.study","ops9.policy","lab7.replay","lab7.workloads","lab7.truth",
                                   "lab754.recovery","lab752.mitigation"),authority=False)


def freeze(root):
    return evidence.publish(root/"protocol",inputs(),lambda _:dict(dev=list(records(True)),test=list(records(False))))


def train(root):
    protocol = evidence.verify(root/"protocol",inputs())
    def build(stage):
        rows = collect(evidence.read(root/"protocol/report.json")["dev"])
        evidence.write(stage/"pairs.json",rows)
        return fit(rows)
    return evidence.publish(root/"development",dict(protocol=protocol),build)


def evaluate(root):
    protocol = evidence.verify(root/"protocol",inputs())
    development = evidence.verify(root/"development",dict(protocol=protocol))
    def build(stage):
        model = evidence.read(root/"development/report.json")
        rows = collect(evidence.read(root/"protocol/report.json")["test"],model)
        evidence.write(stage/"pairs.json",rows)
        return dict(pairs=len(rows),workloads=len({r["tape"] for r in rows}))
    return evidence.publish(root/"evaluation",dict(development=development),build)


def verify(root):
    protocol = evidence.verify(root/"protocol",inputs())
    development = evidence.verify(root/"development",dict(protocol=protocol))
    evaluation = evidence.verify(root/"evaluation",dict(development=development))
    model = evidence.read(root/"development/report.json")
    if model!=fit(evidence.read(root/"development/pairs.json")):
        raise ValueError("Changed challenger")
    manifest = evidence.read(root/"protocol/report.json")
    if manifest!=dict(dev=list(records(True)),test=list(records(False))):
        raise ValueError("Unexpected population")
    rows = evidence.read(root/"evaluation/pairs.json")
    groups = defaultdict(list)
    for i,raw in enumerate(manifest["test"]):
        a,b = rows[2*i:2*i+2]
        if a["tape"]!=b["tape"] or a["regime"]!=raw["split"] or b["regime"]!=raw["split"]+"_impaired":
            raise ValueError("Unpaired workload")
        for row in (a,b):
            arms = row["arms"]
            if (row["seed"]!=raw["seed"] or arms["challenger"]!=arms[row["choice"]] or
                    any(v["cost"]>600 or v["completed"]!=arms["passive"]["completed"] for v in arms.values())):
                raise ValueError("Receipt or budget mismatch")
            groups[row["regime"]].append(row)
    if len(rows)!=2*len(manifest["test"]):
        raise ValueError("Extra trials")
    regimes = {k:summarize(v) for k,v in groups.items()}
    result = dict(protocol=protocol,development=development,evaluation=evaluation,model=model,regimes=regimes,
                  decision="hold" if any(v["failures"] for v in regimes.values()) else "review_only",
                  authority=False,synthetic=True)
    if evidence.publish(root/"release",dict(evaluation=evaluation),lambda _:result)!=result:
        raise ValueError("Changed release")
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze","train","evaluate","verify","run"])
    parser.add_argument("--study",default="reserve01")
    args = parser.parse_args()
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",args.study):
        parser.error("Invalid study name")
    root = ROOT/"artifacts/v9"/args.study
    for command,folder in ((freeze,"protocol"),(train,"development"),(evaluate,"evaluation"),(verify,"release")):
        if args.command in (command.__name__,"run"):
            command(root)
            print(folder,evidence.verify(root/folder),flush=True)
