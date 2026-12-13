"""Audit repeat evidence and compare fixed severity notification policies."""

import argparse
import json
import sqlite3
from bisect import bisect_left, bisect_right
from collections import Counter
from contextlib import closing
from pathlib import Path

from .bgl import write_json
from .early_warning import load_frozen, score_features
from .early_warning_data import MIN_LEAD, iter_labelled_rows, load_episodes
from .early_warning_metrics import COOLDOWN, WarningPolicy
from .windows import HORIZON, LEVELS, STEP, WINDOW, json_rows

OUTPUT_NAME = "v4-warning-quality"
POLICIES = {"baseline": (300, False), "cooldown_10m": (600, False),
            "cooldown_15m": (900, False), "new_evidence": (300, True)}


def open_events(artifacts):
    return closing(sqlite3.connect(f"{(artifacts / 'bgl.sqlite').resolve().as_uri()}?mode=ro", uri=True))


def audit(artifacts, scenario_path):
    from logml_demo.scenario import iter_logs, iter_references, load_scenario

    scenario = load_scenario(scenario_path)
    logs = list(iter_logs(artifacts, scenario_path))
    start, end = (scenario[key] for key in ("visible_start_epoch", "visible_end_epoch_exclusive"))
    config = json.loads((artifacts / "frozen_model_manifest.json").read_text())
    threshold = config["validation_thresholds"]["rule"]["threshold"]
    reviews = []
    previous_tick, previous_ids = None, set()
    for tick in range(start, end + 1, STEP):
        evidence = [log["event_id"] for log in logs
                    if tick - WINDOW <= log["ts"] < tick and log["level"] in LEVELS]
        if len(evidence) < threshold or (previous_tick is not None and tick - previous_tick < COOLDOWN):
            continue
        reviews.append(dict(tick=tick, evidence=evidence, new_ids=sorted(set(evidence) - previous_ids),
                            previous_tick=previous_tick, repeated=previous_ids == set(evidence)))
        previous_tick, previous_ids = tick, set(evidence)

    onsets = sorted(ref["start"] for ref in iter_references(artifacts, scenario_path))
    matched = set()
    for review in reviews:
        tick = review["tick"]
        idx = bisect_right(onsets, tick)
        onset = onsets[idx] if idx < len(onsets) else None
        lead = None if onset is None else onset - tick
        outcome = "unmatched"
        if lead is not None and lead < HORIZON:
            outcome = "late" if lead < MIN_LEAD else "duplicate" if onset in matched else "actionable"
            if outcome == "actionable":
                matched.add(onset)
        elif end < tick + HORIZON:
            outcome = "horizon_truncated"
        review.update(next_onset=onset, lead_seconds=lead, outcome=outcome,
                      horizon_observed=end >= tick + HORIZON)

    without_new = Counter()
    last = {}
    with open_events(artifacts) as db:
        marked_ids = {key for (key,) in db.execute(
            "SELECT event_id FROM labels WHERE location=? AND ts>=? AND ts<?",
            (scenario["location"], scenario["warmup_start_epoch"], end))}
        for row in json_rows(artifacts / "early-warning" / "warnings.test.jsonl"):
            if row["variant"] != "rule":
                continue
            location, tick = row["location"], row["tick"]
            if location in last and not db.execute(
                "SELECT 1 FROM events WHERE location=? AND ts>=? AND ts<? AND level IN (?,?,?,?,?) LIMIT 1",
                (location, max(tick - WINDOW, last[location]), tick, *LEVELS),
            ).fetchone():
                without_new[row["outcome"]] += 1
            last[location] = tick
    return dict(logs=len(logs), levels=dict(Counter(log["level"] for log in logs)),
                marked_fatal=sum(log["level"] == "FATAL" and log["event_id"] in marked_ids for log in logs),
                episodes=len(onsets), reviews=reviews, actionable_episodes=len(matched),
                full_test_without_new_severity=dict(without_new))


def severity_times(db, location, start, end):
    return [ts for (ts,) in db.execute(
        "SELECT ts FROM events WHERE location=? AND ts>=? AND ts<? AND level IN (?,?,?,?,?) ORDER BY ts",
        (location, start, end, *LEVELS))]


def last_severity(times, tick):
    index = bisect_left(times, tick) - 1
    return times[index] if index >= 0 and times[index] >= tick - WINDOW else -1


def compare_variants(artifacts, split, threshold):
    rows, features, latest = [], [], []
    bounds = json.loads((artifacts / "splits.json").read_text())["bounds"][split]
    with open_events(artifacts) as db:
        previous = None
        for loc, tick, values, onset in iter_labelled_rows(artifacts, split):
            if loc != previous:
                times = severity_times(db, loc, *bounds)
                previous = loc
            rows.append((loc, tick, onset))
            features.append(values)
            latest.append(last_severity(times, tick))
    frozen = load_frozen(artifacts)
    scores = score_features(features, frozen["models"])
    episodes = [(loc, start) for loc, start, _ in load_episodes(artifacts, split)]
    rule = WarningPolicy(rows, scores["rule"], episodes)
    results, matches = {}, {}
    for name, (cooldown, gated) in POLICIES.items():
        result = rule.run(threshold, cooldown=cooldown, latest_severity=latest if gated else None)
        matches[name] = {(w["location"], w["onset"]): w["lead_seconds"]
                         for w in result.pop("trace") if w["outcome"] == "actionable"}
        result.pop("by_location")
        results[name] = result
    for name, leads in matches.items():
        results[name]["episode_lead_changes"] = [
            dict(location=loc, onset=onset, baseline=matches["baseline"].get((loc, onset)),
                 candidate=leads.get((loc, onset)))
            for loc, onset in sorted(leads.keys() | matches["baseline"].keys())
        ]
    results["v3_recent"] = WarningPolicy(rows, scores["recent"], episodes).run(
        frozen["policies"]["recent"]["threshold"], trace=False)
    return results


def choose_policy(results):
    baseline = results["baseline"]
    candidates = [name for name in POLICIES if name != "baseline" and results[name]["within_budget"]
                  and results[name]["actionable"] >= baseline["actionable"]
                  and results[name]["non_actionable"] <= 0.9 * baseline["non_actionable"]
                  and results[name]["non_actionable"] < baseline["non_actionable"]]
    return min(candidates, key=lambda name: (-results[name]["actionable"], results[name]["non_actionable"],
                                             POLICIES[name][0]), default="baseline")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("audit", "policies"):
        command = sub.add_parser(name)
        command.add_argument("--artifacts", type=Path, default=Path("artifacts/logml"))
        if name == "audit":
            command.add_argument("--scenario", type=Path, default=Path("artifacts/demo/scenario.json"))
    args = parser.parse_args()
    output = args.artifacts / OUTPUT_NAME
    output.mkdir(parents=True, exist_ok=True)
    if args.command == "audit":
        result = audit(args.artifacts, args.scenario)
        write_json(output / "audit.json", result)
        print(json.dumps(result))
    else:
        threshold = load_frozen(args.artifacts)["policies"]["rule"]["threshold"]
        validation = compare_variants(args.artifacts, "validation", threshold)
        selected = choose_policy(validation)
        write_json(output / "policy-selection.json", {"selected": selected, "threshold": threshold,
                   "policies": POLICIES})
        test = compare_variants(args.artifacts, "test", threshold)
        write_json(output / "policies.json", dict(selected=selected, validation=validation, retrospective_test=test))
        print(json.dumps({"selected": selected, **{
            split: {name: [r["warnings"], r["actionable"]] for name, r in results.items()}
            for split, results in (("validation", validation), ("retrospective_test", test))}}))


if __name__ == "__main__":
    main()
