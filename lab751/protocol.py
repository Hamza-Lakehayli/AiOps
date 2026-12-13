"""Immutable test-only profiles. No challenger fitting or threshold search here."""

import argparse
from collections import Counter
from dataclasses import asdict,dataclass
from math import sin,pi

from lab7 import evidence,workloads
from lab75 import protocol
from .live import BASE,study

FIRST=2_100_000
REGIMES=("test","shift","challenge")
CHALLENGE=("nonlinear_demand","staircase","brief_recovery","error_waves","latency_waves",
           "benign_cycle","benign_pulses","brief_latency","double_slowdown","error_and_latency")


@dataclass(frozen=True)
class Challenge(protocol.Load):
    """Different demand period, service trajectory, and failure shapes than development."""

    def rate(self,t):
        phase=self.elapsed(t)
        base=1.12+.22*sin(2*pi*t/175)
        if self.profile=="nonlinear_demand" and 0<=phase<1100:
            base+=2.25*min(1,phase/660)**2
        elif self.profile=="benign_pulses" and 0<=phase<840 and phase%140<22:
            base=2.7
        return base*self.amplitude

    def service_time(self,t):
        phase=self.elapsed(t)
        if self.profile=="staircase" and 0<=phase<1030:
            return (.65,.85,1.16,1.62,2.05)[min(4,int(phase//170))]
        if self.profile=="brief_recovery" and 0<=phase<115:
            return 1.65
        if self.profile=="double_slowdown" and (0<=phase<290 or 380<=phase<840):
            return 1.9
        return .5


def records():
    seed=FIRST
    for split in REGIMES:
        profiles=CHALLENGE if split=="challenge" else workloads.PROFILES
        for name in profiles:
            for repeat in range(160):
                recipe=dict(split=split,profile=name,repeat=repeat,seed=seed,
                            start=workloads.stream(seed,"fault").randint(1800,2700),
                            reserve_available=False,
                            amplitude=workloads.stream(seed,"amplitude").uniform(.9,1.1),
                            duration=workloads.stream(seed,"duration").uniform(.9,1.1))
                yield dict(recipe=recipe,key=evidence.fingerprint(recipe))
                seed+=1


def tape(record):
    recipe=record["recipe"]
    if (record["key"]!=evidence.fingerprint(recipe) or recipe["split"] not in REGIMES
            or not FIRST<=recipe["seed"]<FIRST+4800):
        raise ValueError("Invalid test recipe")
    if recipe["split"]!="challenge":
        return workloads.generate(protocol.Load(**recipe))
    load=Challenge(**recipe)
    original=workloads.generate(load)
    offers=[]
    for i,(at,delay,code) in enumerate(original.offers):
        t=load.elapsed(at)
        if load.profile in ("error_waves","error_and_latency") and (0<=t<180 or 540<=t<780) and i%5==0:
            code=503
        if load.profile in ("latency_waves","error_and_latency") and 120<=t<940 and t%240<105:
            delay+=1150
        if load.profile=="brief_latency" and 0<=t<700 and t%175<1.5:
            delay+=1150
        offers.append((at,delay,code))
    return workloads.Tape(load,tuple(offers),workloads.signature([asdict(load),offers]))


def inputs():
    return dict(code=evidence.code("lab751.protocol","ops751.alerts","ops75.detection","ops75.observations",
                                   "lab75.telemetry","ops7.rules","lab7.truth","lab7.replay","lab7.workloads"),
                original=evidence.verify(BASE/"protocol",protocol.inputs()),first=FIRST,regimes=REGIMES,
                profiles=CHALLENGE,repeats=160,lag=1,authority=False,stress="v75",
                gates=dict(recall=.90,partial=.80,forecast=.85,precision=.90,burden=1,
                           support=50,days=30,live_p95_s=5),bootstrap=dict(seed=42,draws=1000))


def freeze(root):
    def build(_):
        items=list(records())
        counts=Counter(x["recipe"]["split"] for x in items)
        old={r["recipe"]["seed"] for r in evidence.read(BASE/"protocol/report.json")["records"]}
        seeds={x["recipe"]["seed"] for x in items}
        if counts!=dict.fromkeys(REGIMES,1600) or len(seeds)!=4800 or seeds&old:
            raise ValueError("Incomplete or overlapping cohorts")
        return dict(counts=counts,records=items)
    return evidence.publish(root/"protocol",inputs(),build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    root=study(parser.parse_args().study)
    print(freeze(root)["counts"],evidence.verify(root/"protocol"))
