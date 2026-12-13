"""Event-driven local replica. Physical queue state drives both receipts and measurements."""

from bisect import bisect_left
from dataclasses import dataclass
from math import ceil

from ops7.signals import compose
from ops7.windows import WIDTHS, percentile
from .workloads import END, WARMUP


@dataclass
class Run:
    digest: str
    attempts: list
    keys: list
    arrivals: list
    finishes: list
    end: int = END

    def jobs(self):
        return [(at,done if done<=self.end else None) for at,done in zip(self.arrivals,self.finishes,strict=True)]

    def receipts(self):
        for key,(at,done) in zip(self.keys,self.jobs(),strict=True):
            yield dict(order_id=key,stage="accepted",at=at)
            if done is not None:
                yield dict(order_id=key,stage="completed",at=done)


def simulate(tape, leases=()):
    """A retry keeps the original offer key. Claim in FIFO order, finish independently."""
    calls,accepted = [],[]
    for key,(at,delay,code) in enumerate(tape.offers):
        returned = at+delay/1000
        calls.append((returned,code,delay))
        if code>=500:
            returned += .15
            calls.append((returned,201,150))
        accepted.append((returned,key))
    accepted.sort()
    primary = standby = 0.
    finishes = []
    active = leases if tape.recipe.reserve_available else ()
    for arrival,_ in accepted:
        start = max(arrival,primary)
        reserve = next((max(standby,arrival,a) for a,b in active if max(standby,arrival,a)<b),float("inf"))
        if reserve<start:
            standby = reserve+.5
            finishes.append(standby)
        else:
            primary = start+tape.recipe.service_time(start)
            finishes.append(primary)
    return Run(tape.digest,sorted(calls),[k for _,k in accepted],[a for a,_ in accepted],finishes)


def observed(tape,run,stress=False):
    """Compact five-second projection. Duplicate copies collapse by interval ID.

    Delays of 45s exceed the live age limit; neither these nor missing samples
    contribute to operational decisions. The witness always sees original receipts.
    """
    a = run.arrivals
    c = sorted(run.finishes)
    seen = 0
    samples = []
    oldest = 0
    for t in range(0,END,5):
        dropped = stress and ((t//5+1)%10==0 or 2100<=t<2280)
        if not dropped:
            seen += 1
        delivered = not dropped and not (stress and seen%7==0)
        i,j = bisect_left(a,t),bisect_left(c,t)
        depth = i-j
        # The earliest unfinished ID may precede another worker's completion.
        while oldest<i and run.finishes[oldest]<t:
            oldest += 1
        samples.append((delivered,delivered and not tape.recipe.gap(t),depth,
                        t-a[oldest] if depth else 0,i-bisect_left(a,t-5),j-bisect_left(c,t-5)))
    return samples


def detector_inputs(tape,run,stress=False):
    """Five-second indicators from the virtual event stream, not observer episode labels.

    At tick t, only heartbeats strictly before t have been published. Each worker
    heartbeat exports transitions from its preceding interval. If an interval is
    lost, the corresponding transition IDs are not available to the detector.
    """
    samples = observed(tape,run,stress)
    visible = []
    for at,done in zip(run.arrivals,run.finishes,strict=True):
        start = int(at//5)+1
        finish = int(done//5)+1
        if start < len(samples) and samples[start][1]:
            visible.append((at+120,finish,done,finish<len(samples) and samples[finish][1]))
    calls = [r for r in run.attempts if r[0]<END and samples[int(r[0]//5)][0]]
    for tick in range(5,END+1,5):
        end = tick//5
        gateway = samples[max(0,end-12):end]
        worker = samples[max(0,end-180):end]
        gateway_ok = tick>=60 and sum(s[0] for s in gateway)>=11 and any(s[0] for s in gateway[-2:])
        worker_ok = tick>=900 and sum(s[1] for s in worker)>=162 and any(s[1] for s in worker[-2:])
        recent = calls[bisect_left(calls,(tick-60,)):bisect_left(calls,(tick,))]
        latency = [ms for _,code,ms in recent if code==201]
        due = visible[bisect_left(visible,(tick-300,)):bisect_left(visible,(tick,))]
        errors = sum(code>=500 for _,code,_ in recent)
        misses = sum(not sent or idx>=end or done>deadline for deadline,idx,done,sent in due)
        yield tick, {
            "checkout_errors":(errors/len(recent) if gateway_ok and len(recent)>=50 else None,len(recent)),
            "checkout_latency":(percentile(latency) if gateway_ok and len(latency)>=50 else None,len(latency)),
            "fulfilment_delay":(misses/len(due) if worker_ok and len(due)>=20 else None,len(due)),
        }


def snapshots(tape,run,stress=False):
    """Produce only causal model inputs at minute cadence, no scenario or witness fields."""
    samples = observed(tape,run,stress)
    calls = run.attempts
    rows = []
    for tick in range(WARMUP,END+1,60):
        block = samples[tick//5-180:tick//5]
        ready = [s for s in block if s[1]]
        usable = len(ready)>=162 and any(s[1] for s in block[-2:])
        data = None
        if usable:
            totals = {}
            for width in WIDTHS:
                portion = [s for s in block[-width//5:] if s[1]]
                if len(portion)<ceil(.9*width/5):
                    break
                recent = calls[bisect_left(calls,(tick-width,)):bisect_left(calls,(tick,))]
                failed = sum(code>=500 for _,code,_ in recent)
                totals[width] = (sum(s[4] for s in portion),sum(s[5] for s in portion),None,
                                 failed/len(recent) if recent else None,
                                 percentile([ms for _,code,ms in recent if code==201]),1)
            if len(totals)==3:
                data = compose(ready[-1][2],ready[-1][3],[s[3] for s in ready[:-1]],totals)
        rows.append(dict(tick=tick,features=data))
    return rows
