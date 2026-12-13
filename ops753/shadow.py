"""Resilient monitoring: no incident transport, service writes or action authority."""

import argparse
import json
import sqlite3
import time

from lab7 import evidence
from lab75 import fit
from lab753 import protocol
from ops7.profile import load_profile
from ops75.observations import Bin, STEP
from ops751.alerts import Alerts
from ops751.shadow import read
from ops752.alerts import Router
from ops752.shadow import Shadow
from .forecast import Empirical, Outlook
from .progress import Sampler, valid


class Recheck(Alerts):
    """A questionable positive is advisory, never the first confirmed interruption."""
    def _delay(self, rows, t):
        value, due, visibility = super()._delay(rows, t)
        if not rows[-1].worker:
            return None, due, "unknown"
        if value is not None and any(not b.worker for b in rows[-84:]):
            if .05 < value < .08 and self.conditions["fulfilment_delay"].confirmed is None:
                return None, due, "recheck"
            if value <= .05 and self.conditions["fulfilment_delay"].confirmed is not None:
                return None, due, "recheck"
        return value, due, visibility


def router():
    result = Router()
    result.source = Recheck()
    return result


def fuse(row, progress):
    if valid(progress, row.end):
        return Bin(row.end, row.calls, progress.depth, progress.age, progress.arrivals,
                   progress.completions, progress.finished), "local" if row.worker else "local_only"
    return row, "transport" if row.worker else "blind"


def confidence(source, delay):
    if source == "blind" or delay["value"] is None:
        return "unknown"
    return "full" if source == "local" and delay["visibility"] == "full" else "limited"


class Monitor:
    def __init__(self, root):
        evidence.verify(root/"protocol", protocol.inputs())
        self.learned = Empirical(evidence.read(root/"protocol/report.json")["model"])
        self.outlook = Outlook()
        policy, bundle = fit.load(protocol.BASE)
        self.reference = Shadow(policy, bundle)
        self.trial = Shadow(policy, bundle)
        self.trial.router = router()
        self.sampler = Sampler()

    def step(self, row, progress, clock=time.time, historical=False):
        merged, source = fuse(row, progress)
        sample = self.trial.step(merged, clock, historical=historical)
        sample["source"] = source
        delay = sample["indicators"]["fulfilment_delay"]
        sample["confidence"] = confidence(source, delay)
        sample["stall"] = self.sampler.unchanged >= 4
        sample["learned"] = self.learned.step(sample["short"], row.end)
        sample["outlook"] = self.outlook.step(sample)
        reference = self.reference.step(row, clock, historical=historical)
        return dict(v752=reference, v753=sample)

    def observe(self, home, second):
        progress = self.sampler.sample(home/"orders.sqlite", second)
        if second % STEP:
            return None
        try:
            row = read(home/"platform.sqlite", second)[0]
        except sqlite3.Error:
            row = Bin(second)
        return self.step(row, progress)


def inspect(root, samples):
    if not 1 <= samples <= 720:
        raise ValueError("Expected 1–720 samples")
    home = load_profile().home
    monitor = Monitor(root)
    tick = int(time.time()//STEP)*STEP
    try:
        history = read(home/"platform.sqlite", tick, 1800)
    except sqlite3.Error:
        history = []
    for row in history[:-1]:
        monitor.step(row, None, historical=True)
    for second in range(tick, tick+STEP*(samples-1)+1):
        time.sleep(max(0, second-time.time()))
        result = monitor.observe(home, second)
        if result:
            print(json.dumps(result["v753"], allow_nan=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect"])
    parser.add_argument("--study", default="resilient01")
    parser.add_argument("--samples", type=int, default=1)
    args = parser.parse_args()
    inspect(protocol.study(args.study), args.samples)
