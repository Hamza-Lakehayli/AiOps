"""Offline only: choose a bounded service schedule from observed pressure."""

from bisect import bisect_left
from dataclasses import dataclass
from statistics import mean

from lab7 import truth
from lab7.replay import Run
from lab7.workloads import END
from lab752 import mitigation
from lab753 import recovery as previous

ARMS = ("passive", "v753", "conservative", "extended", "aggressive", "staged", "predictive")
FIXED = {"conservative": (300, 0), "extended": (600, 0), "aggressive": (300, 300)}
BUDGET = 600


@dataclass(frozen=True)
class Pressure:
    depth: int
    arrivals: float
    throughput: float


def pressure(history):
    visible = [row for row in history[-12:] if row.worker]
    if len(visible) < 8 or not history[-1].worker:
        return None
    return Pressure(history[-1].depth, sum(r.arrivals for r in visible)/(5*len(visible)),
                    sum(r.completions for r in visible)/(5*len(visible)))


def project(snapshot, durations):
    """Fluid queue over 12 minutes; compare missed-deadline pressure and rebound."""
    depth = snapshot.depth
    excess = rebound = 0.
    drained = False
    for t in range(0, 720, 5):
        capacity = snapshot.throughput+2*sum(t < d for d in durations)
        depth = max(0., depth+5*(snapshot.arrivals-capacity))
        threshold = max(10, 120*snapshot.arrivals)
        excess += max(0., depth-threshold)*5
        if drained:
            rebound = max(rebound, depth-threshold)
        drained |= depth <= 10
    return dict(excess=excess, rebound=rebound, tail=depth, cost=sum(durations))


def choose(snapshot):
    """Only page-time rates and queue depth enter the decision, never the tape."""
    if snapshot is None:
        return (600, 0), {}
    options = ((0, 0), (300, 0), (600, 0), (540, 60), (480, 120), (420, 180), (300, 300))
    forecasts = {plan:project(snapshot, plan) for plan in options}
    def score(plan):
        f = forecasts[plan]
        return f["excess"]+180*f["rebound"]+30*f["tail"]+f["cost"]*.1
    # A confirmed incident is the entry condition. Passive is a diagnostic control.
    best = min(options[1:], key=score)
    return best, {f"{a}+{b}":f for (a,b), f in forecasts.items()}


def serve(recipe, base, start, plan):
    """FIFO claims. Service already claimed at expiry is allowed to finish."""
    first, second = plan
    if not (0 <= start < END and 0 <= second <= first <= END-start and 0 < sum(plan) <= BUDGET):
        raise ValueError("Invalid lease")
    if not recipe.reserve_available:
        return base, []
    free = [0., start, start]
    stops = (start+first, start+second)
    finishes, primary = [], []
    for arrival in base.arrivals:
        owner = 0
        begin = max(arrival, free[0])
        for i, stop in enumerate(stops, 1):
            at = max(arrival, free[i])
            if at < begin and at < stop:
                owner, begin = i, at
        duration = .5 if owner else recipe.service_time(begin)
        end = begin+duration
        free[owner] = end
        finishes.append(end)
        if not owner:
            primary.append((end, duration))
    return Run(base.digest, base.attempts, base.keys, base.arrivals, finishes), primary


def stable_stop(run, primary, start, plan, blind):
    """Only completed primary work estimates sustainable capacity, excluding the reserve."""
    finishes = sorted(run.finishes)
    consecutive = 0
    for t in range(start+30, start+plan[0], 30):
        last_tick = (t-1)//5*5
        if t < start+plan[1] or any(s in blind for s in range(last_tick-55, last_tick+1, 5)):
            consecutive = 0
            continue
        admitted = bisect_left(run.arrivals, t)
        depth = admitted-bisect_left(finishes, t)
        durations = primary[bisect_left(primary, (t-60,)):bisect_left(primary, (t,))]
        if depth > 10 or len(durations) < 10:
            consecutive = 0
            continue
        times = [d for _, d in durations]
        rate = 1/mean(times)
        demand = (admitted-bisect_left(run.arrivals, t-60))/60
        recent = (admitted-bisect_left(run.arrivals, t-30))/30
        peak = max(demand, recent)
        rebound = depth+180*(1.15*peak-rate)
        safe = max(times) <= 1.20*min(times) and peak <= .85*rate and rebound <= 10
        consecutive = consecutive+1 if safe else 0
        if consecutive >= 4:
            return t
    return start+plan[0]


def setup_cost(page, notices):
    schedule, first = mitigation.schedules(page, notices)
    cost = sum(min(30, END-t) for t, _ in notices)
    if page is not None and first is None:
        cost += min(30, END-page)
    return schedule["prepared"], cost


def compare(tape, base, spans, page, baseline, warnings, snapshot, blind, page_depth):
    start, cost = setup_cost(page, warnings)
    old_start, old_cost = setup_cost(page, baseline)
    status = "no_incident"
    if spans:
        first = spans[0]["confirmed"]
        status = ("censored" if first+600 > END else
                  "premature" if any(t is not None and t < first for t in (start, old_start)) else "paired")
    choice, projections = choose(snapshot) if page is not None else ((0, 0), {})
    plans = dict(**FIXED, staged=(480, 120), predictive=choice)
    cache = {}
    result = dict(status=status, offered=len(tape.offers), page=page, projections=projections, arms={},
                  pressure=vars(snapshot) if snapshot else None, choice=choice)
    for arm in ARMS:
        at = old_start if arm == "v753" else start
        if arm == "passive" or at is None or at >= END:
            at = None
        run, plan, reason = base, (0, 0), "none"
        if at is not None:
            if arm == "v753":
                workers = 2 if page_depth >= 250 else 1
                limit = min(END, at+previous.MAX_LEASE)
                run = previous.serve(tape.recipe, base, at, limit, workers)
                stop = previous.release(run, at, limit) if tape.recipe.reserve_available else limit
                if stop < limit:
                    run = previous.serve(tape.recipe, base, at, stop, workers)
                plan = (stop-at, (stop-at) if workers == 2 else 0)
                reason = "depth" if stop < limit else "expiry"
            else:
                plan = tuple(min(d, END-at) for d in plans[arm])
                run, primary = serve(tape.recipe, base, at, plan)
                reason = "expiry"
                if arm in ("staged", "predictive") and tape.recipe.reserve_available:
                    stop = stable_stop(run, primary, at, plan, blind)
                    if stop < at+plan[0]:
                        plan = (stop-at, plan[1])
                        shortened, _ = serve(tape.recipe, base, at, plan)
                        if any(a != b and min(a,b) < stop for a,b in zip(run.finishes, shortened.finishes, strict=True)):
                            raise ValueError("Early release changed history")
                        run, reason = shortened, "stable"
            if not tape.recipe.reserve_available:
                reason = "unavailable"
        key = at, plan
        if key not in cache:
            actual = spans if run is base else [s for s in truth.episodes(run.attempts, run.jobs(), 0, END)["episodes"]
                                               if s["family"] == "fulfilment_delay"]
            if status == "paired" and (not actual or any(actual[0][k] != spans[0][k] for k in ("onset", "confirmed"))):
                raise ValueError("Mitigation cannot change the original incident")
            record = mitigation._service(tape, run, base, at)
            record.update(recovery_s=mitigation._recovery(actual) if status == "paired" else None,
                          episodes=len(actual), extra=max(0, len(actual)-len(spans)),
                          late_jobs=sum(t-a > 120 for a,t in zip(run.arrivals, run.finishes, strict=True)))
            cache[key] = record
        item = dict(cache[key], start=at, duration=plan, reason=reason,
                    setup_s=0 if arm == "passive" else old_cost if arm == "v753" else cost)
        item["cost_s"] = sum(plan)
        result["arms"][arm] = item
    return result
