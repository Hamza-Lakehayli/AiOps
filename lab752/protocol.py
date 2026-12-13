"""Predeclared mixed-load and abrupt-failure cohorts, independent of the fitted model."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from math import pi, sin
import re

from lab7 import evidence, workloads
from lab75 import fit, protocol as original
from ops7.profile import ROOT

BASE = original.study("reliability01")
FIRST = 3_100_000
REPEATS = 160
PROFILES = ("surge", "capacity", "compound", "checkout_errors", "timeouts",
            "payment_latency", "waves", "fast_recovery", "benign_peak", "healthy")
REGIMES = ("mixed", "abrupt")


def study(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",name):
        raise ValueError("Invalid study ID")
    return ROOT/"artifacts/v752"/name


@dataclass(frozen=True)
class Load(workloads.Recipe):
    base: float
    period: int
    duration: float
    severity: float

    @property
    def scale(self):
        return self.duration

    def rate(self,t):
        phase=self.elapsed(t)
        rate=self.base+.18*sin(2*pi*t/self.period)
        if self.profile=="benign_peak" and 0<=phase<480 and phase%120<25:
            return 3.15
        if self.profile in ("surge","compound") and 0<=phase<950:
            peak=3.4 if self.profile=="surge" else 2.45
            ramp=1. if self.split=="abrupt" else min(1.,phase/510)
            return rate+ramp*(peak*self.severity-rate)
        return rate

    def service_time(self,t):
        phase=self.elapsed(t)
        if self.profile=="fast_recovery" and 0<=phase<100:
            return 1.8
        if self.profile in ("capacity","compound"):
            if self.split=="abrupt":
                if 0<=phase<300 or 390<=phase<780:
                    return (1.95 if self.profile=="capacity" else .94)*self.severity
            elif 0<=phase<990:
                ramp=min(1.,phase/570)
                target=.48 if self.profile=="capacity" else 1.2
                return 1/(2-ramp*(2-target/self.severity))
        return .5


def records():
    seed=FIRST
    for split in REGIMES:
        for name in PROFILES:
            for repeat in range(REPEATS):
                rng=workloads.stream(seed,"shape")
                recipe=Load(split,name,repeat,seed,workloads.stream(seed,"start").randint(1650,2640),
                            workloads.stream(seed,"reserve").randrange(10)!=0,
                            rng.uniform(1.04,1.25),rng.randint(105,235),rng.uniform(.9,1.15),rng.uniform(.93,1.07))
                data=asdict(recipe)
                yield dict(recipe=data,key=evidence.fingerprint(data))
                seed+=1


def tape(record):
    raw=record["recipe"]
    if (record["key"]!=evidence.fingerprint(raw) or raw["split"] not in REGIMES or
            raw["profile"] not in PROFILES or not FIRST<=raw["seed"]<FIRST+len(REGIMES)*len(PROFILES)*REPEATS):
        raise ValueError("Unexpected workload")
    load=Load(**raw)
    demand=workloads.stream(load.seed,"jitter")
    latency=workloads.stream(load.seed,"payment")
    offers=[]
    t=.25
    while t<4200:
        at=round(t+demand.uniform(-.10,.10),6)
        phase=load.elapsed(at)
        delay=latency.randint(30,190)
        code=201
        affected=0<=phase<600 if load.split=="mixed" else (0<=phase<155 or 485<=phase<675)
        if affected:
            if load.profile=="checkout_errors" and len(offers)%7==0:
                code=503
            if load.profile=="timeouts" and len(offers)%9==0:
                code,delay=504,2000
            if load.profile=="payment_latency" or (load.profile=="waves" and phase%160<100):
                delay+=1200
        if load.profile=="compound" and -240<=phase<0:
            delay+=1100
        offers.append((at,delay,code))
        t+=1/load.rate(t)
    return workloads.Tape(load,tuple(offers),workloads.signature([raw,offers]))


def inputs():
    return dict(base=evidence.verify(BASE/"fit",fit.inputs(BASE)),
                code=evidence.code("lab752.protocol","ops752.alerts","ops752.forecast","ops751.alerts",
                                   "lab75.telemetry","lab7.truth","lab7.replay","ops7.rules"),
                regimes=REGIMES,profiles=PROFILES,first=FIRST,repeats=REPEATS,
                horizons={"imminent":"(0,60]","near":"(60,180]","early":"[300,600]"},
                step=5,lag=1,warmup=900,end=5400,cooldown=300,setup=30,lease=300,recovery_cap=600,
                gates=dict(precision=.90,recall=.90,stress=.80,forecast=.85,burden=1,
                           positive=50,days=30,live_delay_s=5),authority=False)


def freeze(root):
    def build(_):
        recipes=list(records())
        counts=Counter(r["recipe"]["split"] for r in recipes)
        if (counts!=dict.fromkeys(REGIMES,1600) or len({r["key"] for r in recipes})!=3200
                or len({r["recipe"]["seed"] for r in recipes})!=3200):
            raise ValueError("Incomplete or repeated cohort")
        return dict(records=recipes,counts=counts)
    return evidence.publish(root/"protocol",inputs(),build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    root=study(parser.parse_args().study)
    print(freeze(root)["counts"],evidence.verify(root/"protocol"))
