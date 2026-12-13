"""Fixed demand and disturbance recipes. No detector, receipts or labels during freeze."""

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re

from ops7.profile import ROOT

PROFILES = ("steady","benign_spike","rising_demand","slow_worker","checkout_timeout",
            "payment_latency","deployment_regression","telemetry_gap","combined_pressure","spontaneous_recovery")
SIZES = {"train":24,"calibration":12,"selection":16,"test":64,"shift":64}
END = 5400
WARMUP = 900


def study_path(study):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}",study):
        raise ValueError("Invalid study name")
    return ROOT/"artifacts/v7/studies"/study


def signature(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Recipe:
    split: str
    profile: str
    repeat: int
    seed: int
    start: int
    reserve_available: bool

    @property
    def scale(self):
        return 1.2 if self.split=="shift" else 1.

    def elapsed(self,t):
        return (t-self.start)/self.scale if t<4200 else float("inf")

    def service_time(self,t):
        age = self.elapsed(t)
        if self.profile in ("slow_worker","combined_pressure","spontaneous_recovery"):
            if 0<=age<(240 if self.profile=="spontaneous_recovery" else 1080):
                return 1/(2-1.5*min(1,age/600))
        return .5

    def rate(self,t):
        base = (.5 if int(t//120)%2==0 else 1.5) if self.split=="shift" else 1.
        age = self.elapsed(t)
        if self.profile=="benign_spike" and 0<=age<30:
            return 3.
        if self.profile=="rising_demand" and 0<=age<1080:
            return base+(3-base)*min(1,age/720)
        return base

    def gap(self,t):
        return self.profile=="telemetry_gap" and 0<=self.elapsed(t)<180


def stream(seed,name):
    return Random(int(sha256(f"{seed}:{name}".encode()).hexdigest(),16))


def recipes(sizes=None, first=700000):
    seed = first
    for split,count in sorted((sizes or SIZES).items()):
        for profile in sorted(PROFILES):
            for repeat in range(count):
                yield Recipe(split,profile,repeat,seed,stream(seed,"fault").randint(1800,2700),
                             stream(seed,"reserve").randrange(10)!=0)
                seed += 1


@dataclass(frozen=True)
class Tape:
    recipe: Recipe
    offers: tuple
    digest: str


def generate(recipe):
    demand,latency = stream(recipe.seed,"jitter"),stream(recipe.seed,"latency")
    spread = .15 if recipe.split=="shift" else .1
    offers = []
    t = .25
    while t < 4200:
        at = round(t+demand.uniform(-spread,spread),6)
        delay = latency.randint(100,200)
        code = 201
        if 0<=recipe.elapsed(at)<600:
            if recipe.profile=="checkout_timeout" and len(offers)%10==9:
                delay,code = 2000,504
            if recipe.profile=="deployment_regression" and len(offers)%8==7:
                code = 503
            if recipe.profile in ("payment_latency","combined_pressure"):
                delay += 1200
        offers.append((at,delay,code))
        t += 1/recipe.rate(t)
    return Tape(recipe,tuple(offers),signature([asdict(recipe),offers]))


def manifest(sizes=None,first=700000):
    return [dict(**asdict(r),digest=generate(r).digest) for r in recipes(sizes,first)]


def regenerate(record):
    tape = generate(Recipe(**{k:v for k,v in record.items() if k!="digest"}))
    if tape.digest!=record["digest"]:
        raise ValueError("Changed tape")
    return tape


def protocol_inputs():
    return {"code":{f:sha256(Path(__file__).with_name(f+".py").read_bytes()).hexdigest()
                    for f in ("workloads","replay","truth")},"sizes":SIZES,"start":700000,
            "warmup":WARMUP,"duration":END,"offer_end":4200,"clock":"virtual_seconds"}


def freeze_protocol(root):
    from .evidence import publish
    def build(_):
        records = manifest()
        if len({r["digest"] for r in records})!=len(records):
            raise ValueError("Duplicate workload")
        return {"records":records,"counts":Counter(r["split"] for r in records)}
    return publish(root/"protocol",protocol_inputs(),build)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["freeze"])
    parser.add_argument("--study",required=True)
    print(freeze_protocol(study_path(parser.parse_args().study))["counts"])
