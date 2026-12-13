"""Fresh service-effect workloads and development-only ETA fit."""

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
from math import pi, sin
from statistics import median

from lab7 import evidence, selection, truth, workloads
from lab7.replay import simulate
from lab75 import fit, telemetry
from lab752 import protocol as previous
from ops752.forecast import project
from ops753.forecast import cell

BASE = previous.BASE
PROFILES = ("normal", "transient", "surge", "memory", "cpu", "pool", "network",
            "retries", "cascade", "intermittent")
REGIMES = ("progressive", "shock")
DEV, FIRST, REPEATS = 4_000_000, 4_100_000, 120


def study(name):
    return previous.study(name).parents[1]/"v753"/name


@dataclass(frozen=True)
class Load(workloads.Recipe):
    base: float
    severity: float
    period: int

    def pressure(self, t):
        phase = self.elapsed(t)
        if not 0 <= phase < 980:
            return 0.
        if self.split == "shock":
            return float(phase < 335 or 415 <= phase < 815)
        return min(1., phase/520)

    def service_time(self, t):
        phase = self.elapsed(t)
        pressure = self.pressure(t)
        if self.profile == "transient" and 0 <= phase < 105:
            return 1.85
        if self.profile == "memory":
            # Accumulating pauses until a restart; shock starts with less headroom.
            pressure = min(1., phase/650 + (.45 if self.split == "shock" else 0)) if 0 <= phase < 980 else 0
            return .5 + 1.5*pressure**2*self.severity
        if self.profile == "cpu":
            return .5 + pressure*(1.32 + .24*sin(t/12))*self.severity
        if self.profile == "cascade":
            return .5 + .6*pressure*self.severity
        return .5

    def rate(self, t):
        nominal = self.base + .16*sin(2*pi*t/self.period)
        peak = {"surge": 3.6, "cascade": 2.45}.get(self.profile)
        return nominal if not peak else nominal + (peak*self.severity-nominal)*self.pressure(t)


def records(development=False):
    seed = DEV if development else FIRST
    for split in REGIMES:
        for profile in PROFILES:
            for repeat in range(8 if development else REPEATS):
                rng = workloads.stream(seed, "shape")
                recipe = Load(split, profile, repeat, seed, rng.randint(1610, 2560),
                              workloads.stream(seed, "reserve").randrange(10) != 0,
                              rng.uniform(1.10, 1.32), rng.uniform(.90, 1.1), rng.randint(90, 235))
                raw = asdict(recipe)
                yield dict(key=evidence.fingerprint(raw), recipe=raw)
                seed += 1


def tape(record, development=False):
    raw = record["recipe"]
    load = Load(**raw)
    first, size = (DEV, 160) if development else (FIRST, 2400)
    if (record["key"] != evidence.fingerprint(raw) or not first <= load.seed < first+size
            or load.profile not in PROFILES or load.split not in REGIMES):
        raise ValueError("Unrecognized or cross-partition workload")
    rng = workloads.stream(load.seed, "demand")
    offers = []
    t = .25
    while t < 4200:
        at = round(t+rng.uniform(-.09, .09), 6)
        phase = load.elapsed(at)
        active = 0 <= phase < 640 if load.split == "progressive" else (0 <= phase < 170 or 440 <= phase < 625)
        code, ms = 201, rng.randint(45, 170)
        if active:
            if load.profile == "pool" and len(offers) % 6 == 0:
                code, ms = 504, 2000
            if load.profile == "retries" and len(offers) % 3 == 0:
                code = 503  # lab7.replay retries once on the original key
            if load.profile == "network" or (load.profile == "intermittent" and phase % 190 < 120):
                ms += rng.randint(1020, 1500)
            if load.profile == "cascade":
                ms += 1200
                if len(offers) % 8 == 0:
                    code = 503
        offers.append((at, ms, code))
        t += 1/load.rate(t)
    return workloads.Tape(load, tuple(offers), workloads.signature([raw, offers]))


def train():
    targets = defaultdict(list)
    for record in records(True):
        run = simulate(tape(record, True))
        spans = [s for s in truth.episodes(run.attempts, run.jobs(), 0, run.end)["episodes"]
                 if s["family"] == "fulfilment_delay"]
        rows = telemetry.collect(run)
        for i, row in enumerate(rows):
            if not 900 <= row.end <= run.end-420 or row.age < 5:
                continue
            estimate = project(rows[i-83:i+1])
            onset = selection.next_event(row.end, spans)
            if estimate and estimate["eta_s"] is not None and onset != "active":
                targets[cell(estimate)].append(min(360, onset-row.end) if onset else 360)
    return {k: dict(n=len(v), eta_s=median(v)) for k, v in targets.items() if len(v) >= 8}


def inputs():
    return dict(base=evidence.verify(BASE/"fit", fit.inputs(BASE)),
                code=evidence.code("lab753.protocol", "ops753.forecast", "ops752.forecast", "lab7.truth",
                                   "lab7.replay", "lab7.workloads", "lab75.telemetry", "lab7.selection",
                                   "ops75.observations", "lab752.protocol"),
                plan=evidence.digest(previous.ROOT/"docs/plans/v753-resilience.md"),
                training=DEV, first=FIRST, repeats=REPEATS, profiles=PROFILES, regimes=REGIMES,
                authority=False)


def freeze(root):
    def build(_):
        manifest = list(records())
        if len({r["recipe"]["seed"] for r in manifest}) != 2400:
            raise ValueError("Incomplete manifest")
        return dict(records=manifest, model=train(), development=160)
    return evidence.publish(root/"protocol", inputs(), build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze"])
    parser.add_argument("--study", required=True)
    root = study(parser.parse_args().study)
    result = freeze(root)
    print(len(result["records"]), "workloads,", len(result["model"]), "ETA cells", evidence.verify(root/"protocol"))
