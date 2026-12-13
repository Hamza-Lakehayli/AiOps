"""Causal BGL features and a separate retrospective label join."""

import argparse
import json
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from operator import itemgetter
from pathlib import Path

from .windows import FEATURE_NAMES as BASE_FEATURES, HORIZON, SPLITS, STEP, WINDOW, included, iter_decisions, json_rows

MIN_LEAD = 60
RECENT_WINDOW = 300
FEATURE_NAMES = BASE_FEATURES + tuple(f"{name}_5m" for name in BASE_FEATURES[:6])


def iter_feature_rows(events, ticks):
    """Yield (tick, features) for requested nonempty windows, without labels."""
    long_windows = iter_decisions(events)
    short_windows = iter_decisions(events, window=RECENT_WINDOW)
    long_tick, long_features = next(long_windows, (None, None))
    short_tick, short_features = next(short_windows, (None, None))
    for tick in ticks:
        while long_tick is not None and long_tick < tick:
            long_tick, long_features = next(long_windows, (None, None))
        if long_tick != tick:
            continue
        while short_tick is not None and short_tick < tick:
            short_tick, short_features = next(short_windows, (None, None))
        recent = short_features[:6] if short_tick == tick else [0] * 6
        yield tick, long_features + recent


def load_episodes(artifacts, split):
    return [(location, start, end) for location, start, end, *_ in
            json_rows(Path(artifacts) / f"episodes.{split}.jsonl")]


def iter_labelled_rows(artifacts, split, *, audit=None):
    """Read only one split, verifying V1 keys/features before dropping active episodes."""
    if split not in SPLITS:
        raise ValueError(f"Unknown split: {split}")
    artifacts = Path(artifacts)
    info = json.loads((artifacts / "splits.json").read_text(encoding="utf-8"))
    lower, upper = info["bounds"][split]
    if tuple(info["numeric_features"]) != BASE_FEATURES or (
        info["window_seconds"], info["step_seconds"], info["horizon_seconds"]
    ) != (WINDOW, STEP, HORIZON):
        raise ValueError("Unexpected V1 feature or window protocol")
    episodes = defaultdict(list)
    for location, start, end in load_episodes(artifacts, split):
        if not lower <= start <= end < upper or (
            episodes[location] and start <= episodes[location][-1][1]
        ):
            raise ValueError(f"Invalid episode ordering or bounds for {location}")
        episodes[location].append((start, end))
    uri = f"{(artifacts / 'bgl.sqlite').resolve().as_uri()}?mode=ro"
    previous_location = ""
    checked = excluded = 0
    with closing(sqlite3.connect(uri, uri=True)) as db:
        groups = groupby(json_rows(artifacts / f"decisions.{split}.jsonl"), key=itemgetter(0))
        for location, group in groups:
            if location <= previous_location or not included(location, info["cohort_percent"]):
                raise ValueError(f"Invalid decision location: {location}")
            previous_location = location
            decisions = [(tick, features) for _, tick, features in group]
            ticks = [tick for tick, _ in decisions]
            if any(tick % STEP or not lower + WINDOW <= tick <= upper - HORIZON for tick in ticks):
                raise ValueError(f"Decision violates split purge or cadence: {location}")
            if any(left >= right for left, right in zip(ticks, ticks[1:])):
                raise ValueError(f"Decision keys are not strictly ordered: {location}")
            events = db.execute(
                """SELECT ts, level, component, message FROM events
                   WHERE location = ? AND ts >= ? AND ts < ? ORDER BY ts, event_id""",
                (location, ticks[0] - WINDOW, ticks[-1]),
            ).fetchall()
            reference = episodes[location]
            starts = [start for start, _ in reference]
            rows = iter_feature_rows(events, ticks)
            for (tick, frozen), (derived_tick, features) in zip(decisions, rows, strict=True):
                if tick != derived_tick or features[:len(BASE_FEATURES)] != frozen:
                    raise ValueError(f"Feature alignment failure at {location}, {tick}")
                checked += 1
                following = bisect_right(starts, tick)
                if following and tick <= reference[following - 1][1]:
                    excluded += 1
                    continue
                onset = starts[following] if following < len(starts) else None
                if onset is not None and onset - tick >= HORIZON:
                    onset = None
                yield location, tick, features, onset
    if checked != info["counts"][split]["windows"]:
        raise ValueError(f"{split}: expected {info['counts'][split]['windows']} V1 keys, checked {checked}")
    if audit is not None:
        audit.update(keys_checked=checked, alignment_errors=0, excluded_in_episode=excluded)


def audit_split(artifacts, split):
    audit = {"split": split}
    positives = negatives = 0
    covered, days = set(), set()
    for location, tick, _, onset in iter_labelled_rows(artifacts, split, audit=audit):
        days.add((location, tick // 86400))
        if onset is None:
            negatives += 1
        else:
            positives += 1
            if onset - tick >= MIN_LEAD:
                covered.add((location, onset))
    audit.update(positive_decisions=positives, negative_decisions=negatives,
                 episodes_total=len(load_episodes(artifacts, split)), episodes_covered=len(covered),
                 contributing_locations=len({location for location, _ in covered}),
                 monitored_location_days=len(days))
    return audit


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    audit_command = commands.add_parser("audit")
    audit_command.add_argument("--artifacts", type=Path, default=Path("artifacts/logml"))
    audit_command.add_argument("--split", choices=SPLITS, required=True)
    args = parser.parse_args()
    result = audit_split(args.artifacts, args.split)
    print(json.dumps(result, indent=2))
    if not result["positive_decisions"] or not result["negative_decisions"]:
        raise SystemExit("Insufficient data: both positive and negative decisions are required")
