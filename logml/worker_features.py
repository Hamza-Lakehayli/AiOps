"""Build the same information-at-tick snapshot offline and in replay."""

from .worker_sim import HEARTBEAT
from .worker_truth import CONFIRMATION_SECONDS

FEATURE_VERSION = 1
STEP = 60
WARMUP = 900
HORIZON = 600
MIN_LEAD = 120
WINDOWS = (60, 300, 900)
MEASURES = ("arrivals", "completions", "retry_count", "balance", "depth_delta", "age_delta")
FEATURES = ("queue_depth", "oldest_wait_s", *(f"{name}_{window}" for window in WINDOWS for name in MEASURES))


def arrival_order(log):
    return log["ingested_at"], log["event_time"], log["event_id"]


def score_inputs_at_tick(logs, tick, *, observed_from=0):
    """One run and instance. Earliest available copy of a sample wins."""
    if tick < observed_from + WARMUP:
        return dict(data_status="warmup", features=None)
    distinct = {}
    for log in sorted(logs, key=arrival_order):
        if log["ingested_at"] > tick:
            break
        distinct.setdefault((log["instance_id"], log["event_id"]), log)
    window = sorted((log for log in distinct.values() if tick - WARMUP <= log["event_time"] < tick),
                    key=lambda log: (log["event_time"], log["event_id"]))
    expected = WARMUP // HEARTBEAT
    if len({log["event_time"] for log in window}) < expected * 0.8 or tick - window[-1]["event_time"] > 90:
        return dict(data_status="insufficient_data", features=None)
    latest = window[-1]
    features = {key: latest[key] for key in FEATURES[:2]}
    for width in WINDOWS:
        rows = [log for log in window if log["event_time"] >= tick - width]
        totals = [sum(row[key] for row in rows) for key in MEASURES[:3]]
        values = [*totals, totals[0] - totals[1],
                  latest["queue_depth"] - rows[0]["queue_depth"] if len(rows) >= 2 else None,
                  latest["oldest_wait_s"] - rows[0]["oldest_wait_s"] if len(rows) >= 2 else None]
        features.update((f"{key}_{width}", value) for key, value in zip(MEASURES, values, strict=True))
    return dict(data_status="ready", features=features)


def iter_tick_inputs(logs, *, start, end, replay=False):
    stream = iter(sorted(logs, key=arrival_order))
    waiting = next(stream, None)
    available = []
    for tick in range(start, end + 1, STEP):
        if replay:
            while waiting is not None and waiting["ingested_at"] <= tick:
                available.append(waiting)
                waiting = next(stream, None)
        snapshot = score_inputs_at_tick(available if replay else logs, tick, observed_from=start)
        yield dict(tick=tick, **snapshot)


def evaluation_label(tick, reference):
    """Return (label, disposition). This function is not used by inference."""
    if not reference["observed_from"] <= tick <= reference["observed_until"]:
        return None, "censored"
    for episode in reference["episodes"]:
        if episode["onset"] <= tick < episode["end"]:
            return None, "active_episode"
        if tick < episode["onset"] <= tick + HORIZON:
            return 1, "evaluable"
    if tick + HORIZON + CONFIRMATION_SECONDS <= reference["observed_until"]:
        return 0, "evaluable"
    return None, "censored"
