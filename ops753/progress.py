"""Local, read-only operational queue telemetry. No receipt or customer fields."""

from contextlib import closing
from math import isfinite
import sqlite3

from ops75.observations import Bin, STEP


def probe(path, tick, width=STEP):
    """Read one committed snapshot. Only transitions strictly before tick count."""
    if not path.is_file():
        return None
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=.2)) as db:
            db.execute("BEGIN")
            depth, head, arrivals = db.execute("""
                SELECT count(*) FILTER (WHERE completed_at IS NULL OR completed_at>=?),
                       min(accepted_at) FILTER (WHERE completed_at IS NULL OR completed_at>=?),
                       count(*) FILTER (WHERE accepted_at>=?)
                FROM orders WHERE accepted_at<?""", (tick, tick, tick-width, tick)).fetchone()
            finished = tuple(db.execute("""
                SELECT completed_at,completed_at-accepted_at FROM orders
                WHERE completed_at>=? AND completed_at<? ORDER BY completed_at""", (tick-width, tick)))
    except sqlite3.Error:
        return None
    return Bin(tick, None, depth, tick-head if depth else 0., arrivals, len(finished), finished)


def valid(sample, tick):
    return (sample is not None and sample.end == tick and sample.worker
            and all(isfinite(x) and x >= 0 for x in
                    (sample.depth, sample.age, sample.arrivals, sample.completions))
            and sample.completions == len(sample.finished)
            and all(tick-STEP <= t < tick and isfinite(age) and age >= 0 for t, age in sample.finished))


class Sampler:
    """One-second checks diagnose stalls; only aligned snapshots enter SLO decisions."""
    def __init__(self):
        self.fast = False
        self.unchanged = 0
        self.last = None
        self.extra = 0

    def sample(self, path, second):
        regular = second % STEP == 0
        if not regular and not self.fast:
            return None
        row = probe(path, second, STEP if regular else 1)
        self.extra += int(not regular)
        if not valid(row, second):
            self.last = None
            self.unchanged = 0
            self.fast = False
            return None
        head = second-row.age if row.depth else None
        if head is not None and self.last == (second-1, head):
            self.unchanged += 1
        else:
            self.unchanged = 0
        self.fast = row.age >= 15 or row.depth >= 30
        self.last = second, head
        return row if regular else None
