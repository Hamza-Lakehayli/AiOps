"""Independent, retrospective service labels. Never import from the detector."""

from bisect import bisect_left
from contextlib import closing
from math import ceil
import sqlite3


def journal(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        attempts = db.execute("SELECT returned, code, duration_ms FROM attempts ORDER BY returned").fetchall()
        receipts = db.execute("SELECT order_id,stage,at FROM receipts ORDER BY seq").fetchall()
    accepted, completed = {}, {}
    for key, stage, at in receipts:
        if stage == "accepted":
            if key in accepted:
                raise ValueError("Duplicate acceptance")
            accepted[key] = at
        elif stage == "completed":
            if key not in accepted or key in completed or at < accepted[key]:
                raise ValueError("Unmatched completion")
            completed[key] = at
    return attempts, [(at,completed.get(key)) for key,at in accepted.items()]


def measurements(attempts, jobs, start, end):
    """Time of client response/timeout and original order deadlines, not log times."""
    calls = sorted((t,code,ms) for t,code,ms in attempts if 200 <= code < 300 or code >= 500)
    deadlines = sorted((accepted+120, finished is None or finished > accepted+120)
                       for accepted,finished in jobs)
    for tick in range(start,end+1,5):
        window = calls[bisect_left(calls,(tick-60,)):bisect_left(calls,(tick,))]
        latencies = sorted(ms for _,code,ms in window if code < 300)
        orders = deadlines[bisect_left(deadlines,(tick-300,)):bisect_left(deadlines,(tick,))]
        yield tick, {
            "checkout_errors": None if len(window)<50 else sum(c>=500 for _,c,_ in window)*100 > 2*len(window),
            "checkout_latency": None if len(latencies)<50 else latencies[ceil(.95*len(latencies))-1] > 1000,
            "fulfilment_delay": None if len(orders)<20 else sum(late for _,late in orders)*20 > len(orders),
        }


def episodes(attempts, jobs, start, end):
    if start%5 or end%5 or end<=start:
        raise ValueError("Expected increasing aligned observation bounds")
    pending, active, recovering = {}, {}, {}
    results = []
    for tick, values in measurements(attempts,jobs,start,end):
        for family, bad in values.items():
            if bad is None:
                pending.pop(family,None)
                recovering.pop(family,None)
            elif bad:
                recovering.pop(family,None)
                if family not in active:
                    onset = pending.setdefault(family,tick)
                    if tick-onset >= (60 if family == "fulfilment_delay" else 30):
                        active[family] = dict(family=family,onset=onset,confirmed=tick,recovered=None)
                        results.append(active[family])
                        del pending[family]
            else:
                pending.pop(family,None)
                if family in active and tick-recovering.setdefault(family,tick) >= 120:
                    active.pop(family)["recovered"] = tick
                    del recovering[family]
    return dict(start=start,end=end,episodes=results,pending=pending)
