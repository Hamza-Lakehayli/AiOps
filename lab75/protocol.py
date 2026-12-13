"""Frozen independent demand and service recipes for V7.5. No outcomes at freeze."""

import argparse
from collections import Counter
from dataclasses import asdict,dataclass
import re

from lab7 import evidence,workloads
from ops7.profile import ROOT

FIRST = 1_100_000
SIZES = dict(train=24,calibration=12,selection=16,test=160,shift=160)
DEV = frozenset(("train","calibration","selection"))
HOLDOUT = frozenset(("test","shift"))


def study(name):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}",name):
        raise ValueError("Invalid study ID")
    return ROOT/"artifacts/v75"/name


@dataclass(frozen=True)
class Load(workloads.Recipe):
    amplitude: float
    duration: float

    @property
    def alternating(self):
        return self.split=="shift" or (self.split in DEV and self.repeat%2==1)

    @property
    def scale(self):
        return self.duration*(1.2 if self.alternating else 1)

    def rate(self,t):
        base = (.5 if int(t//120)%2==0 else 1.5) if self.alternating else 1.
        elapsed = self.elapsed(t)
        if self.profile=="benign_spike" and 0<=elapsed<30:
            base = 3.
        elif self.profile=="rising_demand" and 0<=elapsed<1080:
            base += (3-base)*min(1,elapsed/720)
        return base*self.amplitude


def records():
    for recipe in workloads.recipes(SIZES,FIRST):
        load = Load(**asdict(recipe),amplitude=workloads.stream(recipe.seed,"amplitude").uniform(.9,1.1),
                    duration=workloads.stream(recipe.seed,"duration").uniform(.9,1.1))
        yield dict(recipe=asdict(load),key=evidence.fingerprint(asdict(load)))


def tape(record,allowed):
    if record["recipe"]["split"] not in allowed:
        raise ValueError("Disallowed split")
    if evidence.fingerprint(record["recipe"])!=record["key"]:
        raise ValueError("Changed recipe")
    return workloads.generate(Load(**record["recipe"]))


def inputs():
    return dict(code=evidence.code("lab75.protocol","lab7.workloads","lab7.replay","lab7.truth"),
                sizes=SIZES,first=FIRST,clock="virtual",step_s=5,warmup_s=900,duration_s=5400,
                lag_s=1,early_lead_s=[300,600],authority=False)


def freeze(root):
    def build(_):
        manifest = list(records())
        if len({r["recipe"]["seed"] for r in manifest})!=len(manifest):
            raise ValueError("Repeated seed")
        return dict(records=manifest,counts=Counter(r["recipe"]["split"] for r in manifest))
    return evidence.publish(root/"protocol",inputs(),build)


def partition(root,allowed):
    evidence.verify(root/"protocol",inputs())
    return [r for r in evidence.read(root/"protocol/report.json")["records"] if r["recipe"]["split"] in allowed]


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    print(freeze(study(parser.parse_args().study))["counts"])
