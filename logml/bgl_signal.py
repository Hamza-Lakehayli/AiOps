"""Development-only attribution of BGL coverage and severity-rule misses."""

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

from .early_warning_data import iter_labelled_rows, load_episodes
from .v6_evidence import digest, publish, read, sources
from .warning_quality import open_events
from .windows import LEVELS, build_episodes, next_tick

DEV = ("train", "validation")
WIDTHS = (300, 1800, 3600)


def development_inputs(root):
    files = ["splits.json", "bgl.sqlite", "early-warning/manifest.json"]
    files += [f"{name}.{split}.jsonl" for split in DEV for name in ("decisions", "episodes")]
    return {f: digest(root / f) for f in files}


def available(events, tick, width):
    return bisect_left(events, tick - width) < bisect_left(events, tick)


def classify(episode, flags, events):
    if "anticipated" in flags:
        return "anticipated"
    if not any(available(events, t, 1800) for t in range(next_tick(episode - 600), episode - 59, 60)):
        return "no_prior_event"
    if "opportunity" not in flags:
        return "no_admissible_decision"
    if "suppressed" in flags:
        return "cooldown"
    if "late" in flags:
        return "too_late"
    return "no_crossing"


def opportunities(events, episodes, bounds):
    """Hold boundary purges constant when changing the available history length."""
    starts = [a for a, _ in episodes]
    for i, start in enumerate(starts):
        ticks = [t for t in range(next_tick(start - 600), start - 59, 60)
                 if bounds[0] + 3600 <= t <= bounds[1] - 600 and (not i or t > episodes[i-1][1])]
        yield {width: any(available(events, t, width) for t in ticks) for width in WIDTHS}


def split_profile(root, split):
    if split not in DEV:
        raise ValueError("Development splits only")
    bounds = read(root / "splits.json")["bounds"][split]
    labels, flags = defaultdict(list), defaultdict(set)
    by_location, by_week = defaultdict(Counter), defaultdict(Counter)
    totals, ceilings = Counter(), Counter()
    for loc, start, end in load_episodes(root, split):
        labels[loc].append((start, end))
    with open_events(root) as db:
        for loc, rows in groupby(iter_labelled_rows(root, split), key=lambda r: r[0]):
            previous = last_evidence = None
            severity = [ts for ts, level in db.execute(
                "SELECT ts,level FROM events WHERE location=? AND ts>=? AND ts<? ORDER BY ts", (loc, *bounds))
                        if level in LEVELS]
            for _, tick, x, onset in rows:
                totals["decisions"] += 1
                useful = onset is not None and onset - tick >= 60
                totals["positive_10m"] += onset is not None
                totals["positive_useful"] += useful
                if useful:
                    flags[loc, onset].add("opportunity")
                if sum(x[1:6]) < 2:
                    continue
                if previous is not None and tick - previous < 300:
                    if useful:
                        flags[loc, onset].add("suppressed")
                    continue
                evidence = (bisect_left(severity, tick - 1800), bisect_left(severity, tick))
                totals["warnings"] += 1
                totals["same_severity_inputs"] += last_evidence == evidence
                previous, last_evidence = tick, evidence
                if onset is not None:
                    flags[loc, onset].add("anticipated" if useful else "late")
        for loc, episodes in labels.items():
            independent = build_episodes(ts for ts, in db.execute(
                "SELECT ts FROM labels WHERE location=? ORDER BY ts", (loc,)))
            if episodes != [(a, b) for a, b in independent if bounds[0] <= a <= b < bounds[1]]:
                raise ValueError(f"Episode mismatch for {loc}")
            events = [ts for ts, in db.execute("SELECT ts FROM events WHERE location=? AND ts>=? AND ts<? ORDER BY ts",
                                               (loc, *bounds))]
            for ((start, _), coverage) in zip(episodes, opportunities(events, episodes, bounds), strict=True):
                bucket = classify(start, flags[loc, start], events)
                by_location[loc][bucket] += 1
                by_week[datetime.fromtimestamp(start, timezone.utc).strftime("%G-W%V")][bucket] += 1
                ceilings.update({str(k): int(v) for k, v in coverage.items()})
    buckets = sum(by_week.values(), Counter())
    if sum(buckets.values()) != sum(map(len, labels.values())):
        raise ValueError("Incomplete attribution")
    return dict(buckets=buckets, totals=totals, covered_common_purge=ceilings, locations=by_location, weeks=by_week)


def profile(out, root=Path("artifacts/logml")):
    inputs = dict(inputs=development_inputs(root), code=sources("bgl_signal", "early_warning_data", "windows"))
    return publish(out, inputs, lambda _: {split: split_profile(root, split) for split in DEV})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["profile"])
    parser.add_argument("--out", type=Path, required=True)
    for name, result in profile(parser.parse_args().out).items():
        print(name, result["totals"], result["buckets"], result["covered_common_purge"])
