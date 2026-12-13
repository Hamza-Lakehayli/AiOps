"""Seed partitions, immutable self-clearance model and new workload inventory."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from math import sin

from lab7 import evidence, truth, workloads
from lab7.replay import simulate
from lab75 import telemetry
from lab753 import protocol as former
from ops7.profile import ROOT
from ops752.forecast import project
from ops754.confidence import bucket

BASE = former.study("resilient01")
DEV, FIRST = 5_000_000, 5_100_000
PROFILES, REGIMES = former.PROFILES, former.REGIMES


def study(name):
    return ROOT/"artifacts/v754"/former.study(name).name


@dataclass(frozen=True)
class Load(former.Load):
    duration: int
    pause: int
    ramp: int

    def pressure(self, t):
        age = self.elapsed(t)
        if not 0 <= age < 980:
            return 0.
        if self.split == "shock":
            return float(age < self.ramp or self.ramp+self.pause <= age < 840)
        return min(1., age/self.ramp)

    def service_time(self, t):
        if self.profile == "transient":
            return 1.85*self.severity if 0 <= self.elapsed(t) < self.duration else .5
        return super().service_time(t)

    def rate(self, t):
        return super().rate(t) + .06*sin(t/17)


def records(training=False):
    seed = DEV if training else FIRST
    for split in REGIMES:
        for profile in PROFILES:
            for i in range(12 if training else 120):
                rng = workloads.stream(seed, "shape")
                load = Load(split, profile, i, seed, rng.randint(1600, 2610),
                            workloads.stream(seed, "reserve").randrange(10) != 0,
                            rng.uniform(1.12, 1.34), rng.uniform(.90, 1.1), rng.randint(90, 250),
                            rng.randint(55, 170), rng.randint(60, 145),
                            rng.randint(290, 390) if split == "shock" else rng.randint(460, 590))
                raw = asdict(load)
                yield dict(key=evidence.fingerprint(raw), recipe=raw)
                seed += 1


def tape(record, training=False):
    raw = record["recipe"]
    load = Load(**raw)
    first, count = (DEV, 240) if training else (FIRST, 2400)
    if (not first <= load.seed < first+count or record["key"] != evidence.fingerprint(raw)
            or load.split not in REGIMES or load.profile not in PROFILES):
        raise ValueError("Invalid study partition")
    rng = workloads.stream(load.seed, "checkout")
    offers = []
    t = .25
    while t < 4200:
        at = round(t+rng.uniform(-.09, .09), 6)
        age = load.elapsed(at)
        code, ms = 201, rng.randint(45, 185)
        active = 0 <= age < 650 if load.split == "progressive" else 0 <= age < 175 or 440 <= age < 630
        if active:
            if load.profile == "pool" and len(offers) % 6 == 0:
                code, ms = 504, 2000
            elif load.profile == "retries" and len(offers) % 3 == 0:
                code = 503
            elif load.profile == "network" or (load.profile == "intermittent" and age % 195 < 120):
                ms += rng.randint(1020, 1500)
            elif load.profile == "cascade":
                ms += 1200
                if len(offers) % 8 == 0:
                    code = 503
        offers.append((at, ms, code))
        t += 1/load.rate(t)
    return workloads.Tape(load, tuple(offers), workloads.signature([raw, offers]))


def train():
    groups = defaultdict(Counter)
    for record in records(True):
        run = simulate(tape(record, True))
        spans = [s for s in truth.episodes(run.attempts, run.jobs(), 0, run.end)["episodes"]
                 if s["family"] == "fulfilment_delay"]
        rows = telemetry.collect(run)
        visited = set()
        for i, row in enumerate(rows):
            if row.age < 5 or row.depth <= 10 or not 900 <= row.end <= run.end-300:
                continue
            if any(s["onset"] <= row.end < (s["recovered"] or run.end) for s in spans):
                continue
            estimate = project(rows[i-83:i+1])
            if not estimate or estimate["eta_s"] is None:
                continue
            key = bucket(estimate, rows[i-11:i+1])
            if key in visited:
                continue
            visited.add(key)
            clear = (any(r.depth <= 10 for r in rows[i+1:i+49])
                     and not any(row.end < s["onset"] <= row.end+240 for s in spans))
            groups[key]["n"] += 1
            groups[key]["clear"] += int(clear)
    return {k:dict(**v, clear_rate=(v["clear"]+1)/(v["n"]+2)) for k,v in groups.items() if v["n"] >= 5}


def inputs():
    return dict(previous=evidence.verify(BASE/"protocol", former.inputs()),
                plan=evidence.digest(ROOT/"docs/plans/v754-confidence.md"),
                code=evidence.code("lab754.protocol", "ops754.confidence", "ops753.shadow",
                                   "ops751.alerts", "ops752.alerts", "ops7.rules", "ops753.progress"),
                training=DEV, test=FIRST, authority=False)


def freeze(root):
    def build(_):
        test = list(records())
        if len({r["recipe"]["seed"] for r in test}) != 2400:
            raise ValueError("Incomplete workload inventory")
        return dict(records=test, training=240, model=train())
    return evidence.publish(root/"protocol", inputs(), build)


def models(root):
    evidence.verify(root/"protocol", inputs())
    return (evidence.read(root/"protocol/report.json")["model"],
            evidence.read(BASE/"protocol/report.json")["model"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze"])
    parser.add_argument("--study", required=True)
    root = study(parser.parse_args().study)
    report = freeze(root)
    print(len(report["records"]), len(report["model"]), evidence.verify(root/"protocol"))
