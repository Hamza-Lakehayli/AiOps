"""Standalone, read-only confidence monitor for one local shop profile."""

import argparse
import json
import sqlite3
import time

from lab75 import fit
from lab753.protocol import BASE as LONG
from lab754 import protocol
from ops7.profile import load_profile
from ops75.observations import Bin
from ops751.shadow import read
from ops752.alerts import Router
from ops752.shadow import Shadow
from ops753.forecast import Outlook
from ops753.progress import Sampler
from ops753.shadow import fuse, router
from .confidence import Confidence, Corroborated


def candidate():
    engine = Router()
    engine.source = Corroborated()
    return engine


class Monitor:
    def __init__(self, root):
        self.reference = Shadow(*fit.load(LONG))
        self.reference.router = router()
        self.trial = candidate()
        self.policy = Confidence(*protocol.models(root))
        self.outlook = Outlook()
        self.sampler = Sampler()

    def step(self, row, progress, clock=time.time, historical=False):
        merged, source = fuse(row, progress)
        before = self.reference.step(merged, clock, historical=historical)
        decisions = self.trial.step(merged)
        delay = decisions["fulfilment_delay"]
        if delay["state"] != before["indicators"]["fulfilment_delay"]["state"]:
            raise ValueError("Unexpected delay detector change")
        now = clock()
        short = self.policy.step(merged, delay, before["short"], now)
        published = clock()
        stale = historical or before["stale"] or not 0 <= published-row.end < 5
        if stale:
            for d in decisions.values():
                d.update(page=False, event=None, baseline_page=False, baseline_event=None)
            short.update(usable=False, event=None, band=None, level="unknown")
        short["published"] = published
        sample = dict(tick=row.end, published=published, source=source, indicators=decisions,
                      mode="shadow", authority=False, stale=stale, short=short, early=before["early"],
                      stall=self.sampler.unchanged >= 4)
        sample["outlook"] = self.outlook.step(sample)
        return dict(v753=before, v754=sample)

    def observe(self, home, second, masked=False):
        progress = self.sampler.sample(home/"orders.sqlite", second)
        if second % 5:
            return None
        try:
            row = Bin(second) if masked else read(home/"platform.sqlite", second)[0]
        except sqlite3.Error:
            row = Bin(second)
        return self.step(row, progress)


def inspect(root, samples):
    if not 1 <= samples <= 720:
        raise ValueError("Expected 1–720 samples")
    monitor = Monitor(root)
    home = load_profile().home
    start = int(time.time()//5)*5
    try:
        history = read(home/"platform.sqlite", start, 1800)
    except sqlite3.Error:
        history = []
    for row in history[:-1]:
        monitor.step(row, None, historical=True)
    for second in range(start, start+5*samples-4):
        time.sleep(max(0, second-time.time()))
        pair = monitor.observe(home, second)
        if pair:
            print(json.dumps(pair["v754"], allow_nan=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect"])
    parser.add_argument("--study", default="stable01")
    parser.add_argument("--samples", type=int, default=1)
    args = parser.parse_args()
    inspect(protocol.study(args.study), args.samples)
