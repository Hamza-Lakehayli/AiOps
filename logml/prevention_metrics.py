"""Independent observer and paired, workload-level inference."""

from collections import Counter

import numpy as np

from .detection_audit import ratio
from .prevention_policy import LEASE, LIMIT, SPACING
from .worker_sim import WORK_PER_JOB


def outcome(tape, trial):
    state = trial.state
    end = len(tape.service)-1
    n = len(tape.arrivals)
    done = len(state.completions)
    if (trial.digest != tape.digest or state.instance != trial.digest[:20] or state.admitted != n
            or len(state.transitions) != end+1 or trial.events[-1]["event"] != "closed"
            or list(state.queue) != list(enumerate(tape.arrivals[done:], done+1))
            or list(state.completions) != list(range(1, done+1))
            or state.work != done*WORK_PER_JOB + state.progress or not 0 <= state.progress < WORK_PER_JOB):
        raise ValueError("Unpaired tape, incomplete trial or lost jobs")
    admitted = completed = area = 0
    for t, step in enumerate(state.transitions):
        if admitted < n and tape.arrivals[admitted] == t:
            admitted += 1
        for job in step.acknowledged:
            completed += 1
            if completed != job or state.completions.get(job) != t:
                raise ValueError("Invalid acknowledgement")
        if step.time != t or step.pending != admitted-completed or completed > admitted:
            raise ValueError("Invalid queue history")
        if t < end:
            area += step.pending
    delays = [state.completions.get(i, end)-a for i,a in enumerate(tape.arrivals, 1)]
    if sum(delays) != area or done != completed:
        raise ValueError("Invalid job exposure")
    episodes = state.truth()["episodes"]
    starts = [e for e in trial.events if e["event"] == "activated"]
    releases = [e for e in trial.events if e["event"] == "released"]
    lengths = [e["reserve_seconds"] for e in releases]
    if (not len(starts) == len(releases) <= LIMIT or any(not 0 < length <= LEASE for length in lengths)
            or any(b["t"]-a["t"] < SPACING for a,b in zip(starts, starts[1:]))
            or sum(lengths) != trial.events[-1]["reserve_seconds"]):
        raise ValueError("Reserve budget mismatch")
    return dict(digest=trial.digest, instance=state.instance, end=end, arrived=n, completed=done, pending=n-done,
                queue_area=area, remaining_work=(n-done)*WORK_PER_JOB-state.progress, delays=delays,
                episodes=len(episodes), onset=episodes[0]["onset"] if episodes else None,
                stalled_s=sum(e["end"]-e["onset"] for e in episodes), reserve_s=sum(lengths),
                requests=sum(e.get("action") == "request_reserve" for e in trial.events),
                failures=sum(not e["available"] for e in starts), activations=len(starts),
                leases=[dict(start=a["t"], alert=a["alert_tick"], release=b["t"], reason=b["reason"])
                        for a,b in zip(starts, releases)])


def pair(base, arm):
    if any(base[k] != arm[k] for k in ("digest", "instance", "end", "arrived")):
        raise ValueError("Non-matching arms")
    before, after = base["onset"], arm["onset"]
    first = arm["leases"][0] if arm["leases"] else None
    lead = before-first["start"] if before is not None and first else None
    if before is None:
        kind = "induced" if after is not None else "neither"
    elif after is not None:
        kind = "both"
    elif lead is None or lead <= -120:
        raise ValueError("Unexplained change before intervention")
    else:
        kind = "early" if lead > 0 else "mitigated"
    return dict(kind=kind, lead_s=lead, alert_lead_s=before-first["alert"] if lead is not None else None,
                later_stall=kind == "both" and after > before, unnecessary=arm["activations"] if before is None else 0,
                net=int(before is not None)-int(after is not None),
                early_net=int(kind == "early")-int(kind == "induced"))


def bootstrap_indices(families):
    rng = np.random.default_rng(42)
    labels = np.array(families)
    groups = [np.flatnonzero(labels == name) for name in sorted(set(families))]
    return np.concatenate([g[rng.integers(len(g), size=(1000, len(g)))] for g in groups], axis=1)


def interval(values, indices):
    means = np.asarray(values)[indices].mean(axis=1)
    return dict(mean=float(np.mean(values)), interval_95=np.percentile(means, [2.5, 97.5]).tolist())


def aggregate(rows, indices):
    counts = Counter(r["pair"]["kind"] for r in rows)
    net = [r["pair"]["net"] for r in rows]
    early = [r["pair"]["early_net"] for r in rows]
    delays = [v for r in rows for v in r["delays"]]
    complete = [v for r in rows for v in r["delays"][:r["completed"]]]
    totals = {k: sum(r[k] for r in rows) for k in ("arrived", "completed", "pending", "queue_area", "episodes",
              "stalled_s", "requests", "failures", "activations", "reserve_s", "remaining_work")}
    exposure = sum(r["end"] for r in rows)
    return dict(**totals, runs=len(rows), stalled_runs=sum(r["onset"] is not None for r in rows),
                pairs={k: counts[k] for k in ("early", "mitigated", "induced", "both", "neither")},
                prevented_pairs=counts["early"]+counts["mitigated"],
                later_stalls=sum(r["pair"]["later_stall"] for r in rows),
                unnecessary=sum(r["pair"]["unnecessary"] for r in rows),
                net_avoided=interval(net, indices), early_avoided=interval(early, indices),
                net_per_100=100*sum(net)/len(rows), worst_s=max(delays, default=None),
                throughput_per_hour=ratio(3600*totals["completed"], exposure),
                duty=ratio(totals["reserve_s"], exposure),
                cost_per_net_avoided_s=ratio(totals["reserve_s"], sum(net)) if sum(net)>0 else None,
                completed_p50_p95=np.percentile(complete, [50, 95]).tolist() if complete else None,
                restricted_p50_p95=np.percentile(delays, [50, 95]).tolist() if delays else None)
