"""Paired service sensitivity. Uses only simulated capacity, never a service client."""

from bisect import bisect_left
from collections import Counter

from lab7 import truth
from lab7.metrics import interval
from lab7.replay import Run
from lab7.workloads import END
from lab752 import mitigation

MAX_LEASE = 450
ARMS = (*mitigation.ARMS, "adaptive")


def serve(recipe, base, start, stop, workers):
    """Claim in arrival order, primary first on ties, as in lab7.replay."""
    if not (workers in (1, 2) and 0 <= start < stop <= min(END, start+MAX_LEASE)):
        raise ValueError("Invalid reserve schedule")
    if not recipe.reserve_available:
        return base
    primary = 0.
    standby = [start]*workers
    finishes = []
    for arrival in base.arrivals:
        next_primary = max(arrival, primary)
        i = 0 if workers == 1 or standby[0] <= standby[1] else 1
        next_spare = max(arrival, standby[i])
        if next_spare < min(next_primary, stop):
            standby[i] = next_spare+.5
            finishes.append(standby[i])
        else:
            primary = next_primary+recipe.service_time(next_primary)
            finishes.append(primary)
    return Run(base.digest, base.attempts, base.keys, base.arrivals, finishes)


def release(run, start, limit):
    """Require drained snapshots spanning 60 s. No future arrival or finish contributes."""
    finished = sorted(run.finishes)
    drained = None
    for tick in range(start+30, limit, 30):
        depth = bisect_left(run.arrivals, tick)-bisect_left(finished, tick)
        if depth > 10:
            drained = None
        elif drained is None:
            drained = tick
        elif tick-drained >= 60:
            return tick
    return limit


def compare(tape, base, spans, page, notices, depth):
    result = mitigation.compare(tape, base, spans, page, notices)
    schedule, warning = mitigation.schedules(page, notices)
    start = schedule["prepared"]
    # Every warning incurs preparation, including unneeded and expired ones.
    result["prep_cost_s"] = sum(min(mitigation.SETUP, END-t) for t, _ in notices)
    if page is not None and warning is None:
        result["prep_cost_s"] += min(mitigation.SETUP, END-page)
    result["fixed_prep_s"] = min(mitigation.SETUP, END-page) if page is not None else 0
    result["page"] = page
    if start is None or start >= END:
        result["arms"]["adaptive"] = dict(result["arms"]["passive"], workers=0, duration=0, start=None)
        return result
    workers = 2 if depth >= 250 else 1
    limit = min(END, start+MAX_LEASE)
    run = serve(tape.recipe, base, start, limit, workers)
    stop = release(run, start, limit) if tape.recipe.reserve_available else limit
    if stop < limit:
        shortened = serve(tape.recipe, base, start, stop, workers)
        if any(a != b and min(a, b) < stop for a, b in zip(run.finishes, shortened.finishes, strict=True)):
            raise ValueError("Release changed past service")
        run = shortened
    actual = [s for s in truth.episodes(run.attempts, run.jobs(), 0, END)["episodes"]
              if s["family"] == "fulfilment_delay"] if run is not base else spans
    paired = result["status"] == "paired"
    if paired and (not actual or any(actual[0][k] != spans[0][k] for k in ("onset", "confirmed"))):
        raise ValueError("Changed the incident before mitigation")
    record = mitigation._service(tape, run, base, start)
    record.update(start=start, workers=workers, duration=stop-start, cost_s=workers*(stop-start),
                  recovery_s=mitigation._recovery(actual) if paired else None,
                  induced=int(len(actual) > len(spans)),
                  late_jobs=sum(t-at > 120 for at, t in zip(run.arrivals, run.finishes, strict=True)))
    result["arms"]["adaptive"] = record
    return result


def summarize(items, draws):
    result = mitigation.aggregate(items, draws)
    trial = [r["arms"]["adaptive"] for r in items]
    paired = result["status"]["paired"]
    elapsed = [r["recovery_s"] or 0 for r in trial]
    summary = {k: sum(r[k] for r in trial) for k in
               ("completed", "starts", "cost_s", "delay_s", "unavailable", "induced", "late_jobs")}
    summary.update(mean_run_p95_s=sum(r["p95_s"] for r in trial)/len(trial),
                   restricted_recovery_s=sum(elapsed)/paired if paired else None,
                   workers=Counter(str(r["workers"]) for r in trial),
                   early_release=sum(0 < r["duration"] < MAX_LEASE and r["start"]+r["duration"] < END
                                     for r in trial))
    result["arms"]["adaptive"] = summary
    result["adaptive_vs"] = {}
    result["setup_cost_s"] = dict(passive=0, fixed=sum(r["fixed_prep_s"] for r in items),
                                  prepared=sum(r["prep_cost_s"] for r in items),
                                  adaptive=sum(r["prep_cost_s"] for r in items))
    for arm in mitigation.ARMS:
        old = [r["arms"][arm] for r in items]
        baseline = [r["recovery_s"] or 0 for r in old]
        gain = [a-b for a, b in zip(baseline, elapsed, strict=True)]
        result["adaptive_vs"][arm] = dict(
            reduction=sum(gain)/sum(baseline) if sum(baseline) else None,
            reduction_95=interval(gain, baseline, draws), slower_pairs=sum(v < 0 for v in gain),
            faster_pairs=sum(v > 0 for v in gain),
            more_late_jobs=sum(a["late_jobs"] > b["late_jobs"] for a, b in zip(trial, old, strict=True)))
    return result
