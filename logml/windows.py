"""Build bounded, time-ordered BGL decision windows and independent targets."""

import hashlib
import json
import sqlite3
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from itertools import groupby
from operator import itemgetter

from .bgl import write_json

STEP = 60
WINDOW = 1800
HORIZON = 600
EPISODE_GAP = 300
LEVELS = ("WARNING", "SEVERE", "ERROR", "FATAL", "FAILURE")
FEATURE_NAMES = (
    "n_logs", *(f"n_{level.lower()}" for level in LEVELS),
    "n_components", "message_missing_fraction", "seconds_since_last_log",
)
SPLITS = ("train", "validation", "test")


def severity_rule_scores(features):
    """Count the five severity levels in the canonical feature order."""
    return features[..., 1:1 + len(LEVELS)].sum(axis=-1)


def next_tick(ts):
    return (ts // STEP + 1) * STEP


def build_episodes(timestamps):
    start = last = None
    for ts in timestamps:
        if last is None or ts - last > EPISODE_GAP:
            if last is not None:
                yield start, last
            start = ts
        last = ts
    if last is not None:
        yield start, last


def assign_split(t, bounds, window=WINDOW):
    for name, (start, end) in bounds.items():
        if t - window >= start and t + HORIZON <= end:
            return name
    return None


def joined_episode(t, starts):
    idx = bisect_left(starts, t)
    if idx < len(starts) and starts[idx] < t + HORIZON:
        return starts[idx]
    return None


def iter_decisions(events, window=WINDOW):
    """Events are ordered tuples (ts, level, component, message) for one location."""
    if not events:
        return
    left = right = 0
    levels, components = Counter(), Counter()
    empty = 0
    tick = next_tick(events[0][0])
    while left < len(events):
        while right < len(events) and events[right][0] < tick:
            _, level, component, message = events[right]
            levels[level] += 1
            components[component] += 1
            empty += not message
            right += 1
        while left < right and events[left][0] < tick - window:
            _, level, component, message = events[left]
            levels[level] -= 1
            components[component] -= 1
            if not components[component]:
                del components[component]
            empty -= not message
            left += 1
        if left < right:
            yield tick, [
                right - left, *(levels[level] for level in LEVELS), len(components),
                empty / (right - left), tick - events[right - 1][0],
            ]
            tick += STEP
        elif right < len(events):
            tick = next_tick(events[right][0])
        else:
            break


def coverage(start, event_times, bounds, split, window):
    for t in range(next_tick(start - HORIZON), start, STEP):
        if assign_split(t, bounds, window) == split:
            first = bisect_left(event_times, t - window)
            if first < len(event_times) and event_times[first] < t:
                return True
    return False


def included(location, percent):
    return int(hashlib.sha256(location.encode()).hexdigest()[:8], 16) % 100 < percent


def bounds_from_profile(profile):
    first, last = profile["first_ts"], profile["last_ts"]
    edge1, edge2 = ((first + (last - first) * p // 100) // STEP * STEP for p in (70, 80))
    return dict(zip(SPLITS, ((first, edge1), (edge1, edge2), (edge2, last + 1)), strict=True))


def json_rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def locations_with_events(db, percent):
    keys = db.execute("SELECT DISTINCT location FROM events ORDER BY location").fetchall()
    for (location,) in keys:
        if included(location, percent):
            yield location, db.execute(
                "SELECT ts,level,component,message FROM events WHERE location=? ORDER BY ts,event_id",
                (location,),
            ).fetchall()


def _write_windows(out, bounds, percent):
    counts = {s: Counter() for s in SPLITS}
    active_days = defaultdict(set)
    purged = 0
    with closing(sqlite3.connect(out / "bgl.sqlite")) as db, ExitStack() as stack:
        outputs = {
            (kind, split): stack.enter_context((out / f"{kind}.{split}.jsonl").open("w", encoding="utf-8"))
            for kind in ("decisions", "targets", "episodes") for split in SPLITS
        }

        def write(kind, split, row):
            outputs[kind, split].write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

        labels = {
            loc: list(build_episodes(row[1] for row in rows))
            for loc, rows in groupby(
                db.execute("SELECT location,ts FROM labels ORDER BY location,ts"), key=itemgetter(0)
            )
            if included(loc, percent)
        }
        for location, events in locations_with_events(db, percent):
            counts_for_location = defaultdict(list)
            times = [event[0] for event in events]
            for start, end in labels.get(location, ()):
                split = next((s for s, (a, b) in bounds.items() if a <= start <= end < b), None)
                if split is None:
                    purged += 1
                    continue
                c5 = coverage(start, times, bounds, split, 300)
                c30 = coverage(start, times, bounds, split, WINDOW)
                counts_for_location[split].append((start, end))
                counts[split].update(episodes=1, covered_5m=c5, covered_30m=c30)
                write("episodes", split, [location, start, end, c5, c30])
            starts = {s: [e[0] for e in counts_for_location[s]] for s in SPLITS}
            for tick, features in iter_decisions(events):
                split = assign_split(tick, bounds)
                if split is None:
                    continue
                episode = joined_episode(tick, starts[split])
                active_days[split].add((location, tick // 86400))
                counts[split].update(windows=1, positive_windows=episode is not None)
                write("decisions", split, [location, tick, features])
                write("targets", split, [location, tick, int(episode is not None), episode])
        for s in SPLITS:
            counts[s]["monitored_location_days"] = len(active_days[s])
    return counts, purged


def build_windows(out):
    profile = json.loads((out / "profile.json").read_text(encoding="utf-8"))
    bounds = bounds_from_profile(profile)
    cohort = 5
    counts, purged = _write_windows(out, bounds, cohort)

    def sufficient():
        return all(c["covered_30m"] >= 30 and 0 < c["positive_windows"] < c["windows"]
                   for c in (counts["train"], counts["validation"]))

    if not sufficient():
        cohort = 20
        counts, purged = _write_windows(out, bounds, cohort)
    result = {
        "target": "bgl_future_alert_episode", "cohort_percent": cohort,
        "bounds": bounds, "counts": counts, "purged_episodes": purged,
        "window_seconds": WINDOW, "step_seconds": STEP, "horizon_seconds": HORIZON,
        "episode_gap_seconds": EPISODE_GAP, "development_sufficient": sufficient(),
        "numeric_features": FEATURE_NAMES,
    }
    write_json(out / "splits.json", result)
    return result
