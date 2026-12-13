"""Publish test data and verify a Delta export against the frozen BGL replay."""

import argparse
import json
from math import isclose
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from logml.bgl import write_json
from logml.windows import FEATURE_NAMES, STEP
from logml_demo.lakehouse_source import load_export
from logml_demo.replay import create_run_topic, iter_envelopes, publish_run
from logml_demo.scenario import DEFAULT_ARTIFACTS, DEFAULT_SCENARIO, iter_logs, load_scenario


def publish(artifacts, scenario_path, output, bootstrap, load_count):
    if load_count is None:
        scenario = load_scenario(scenario_path)
        logs = iter_logs(artifacts, scenario_path)
    else:
        start = 1_800_000_000
        scenario = dict(location="lake-load", warmup_start_epoch=start - 1800,
                        visible_start_epoch=start, visible_end_epoch_exclusive=start + 300,
                        logs_total=load_count)
        logs = (dict(event_id=f"load:{i:09d}", ts=start + i // 1000, location="lake-load",
                     level="ERROR" if i % 30 == 0 else "INFO", component="worker", message="synthetic load")
                for i in range(load_count))
        scenario["visible_end_epoch_exclusive"] = start + (load_count // 60_000 + 1) * 60
    started = perf_counter()
    run_id = uuid4().hex
    topic = create_run_topic(bootstrap, run_id)
    result = publish_run(bootstrap, topic, run_id, logs, scenario, speed_multiplier=100000, timeout=150)
    if not result["completed"] or result["acked_logs"] != scenario["logs_total"]:
        raise ValueError(f"Incomplete Kafka publication: {result}")
    output.mkdir(parents=True, exist_ok=True)
    info = dict(run_id=run_id, topic=topic, published_seconds=perf_counter() - started, **result)
    write_json(output / "scenario.json", scenario)
    write_json(output / "publication.json", info)
    return info


def check(artifacts, scenario_path, export, report_path):
    from logml.early_warning_data import FEATURE_NAMES as ALL_FEATURES, iter_feature_rows
    from logml_demo.scoring import LiveScorer

    scenario, actual_logs = load_export(export)
    expected_scenario = load_scenario(scenario_path)
    expected_logs = list(iter_logs(artifacts, scenario_path))
    if scenario != expected_scenario:
        raise ValueError("Delta export scenario differs from the SQLite reference")
    for index, pair in enumerate(zip(actual_logs, expected_logs, strict=True)):
        if pair[0] != pair[1]:
            raise ValueError(f"Silver differs at log {index}: {pair[0]['event_id']} / {pair[1]['event_id']}")
    start, end = (scenario[key] for key in ("visible_start_epoch", "visible_end_epoch_exclusive"))
    ticks = range(start, end + 1, STEP)
    features = dict(iter_feature_rows([(row["ts"], row["level"], row["component"], row["message"])
                                      for row in expected_logs], ticks))
    with (export / "windows.jsonl").open(encoding="utf-8") as stream:
        for tick, line in zip(ticks, stream, strict=True):
            row = json.loads(line)
            expected = features.get(tick)
            if row["tick"] != tick or row["empty"] != (expected is None):
                raise ValueError(f"Gold tick/empty status differs at {tick}")
            if expected is not None:
                for name, value in zip(ALL_FEATURES, expected, strict=True):
                    if not isclose(row[name], value, abs_tol=1e-6):
                        raise ValueError(f"Gold feature mismatch: {tick=} {name=} {row[name]} vs {value}")
    run_id = json.loads((export / "manifest.json").read_text(encoding="utf-8"))["run_id"]

    def score(rows):
        scorer = LiveScorer.load(artifacts, location=scenario["location"])
        for envelope in rows:
            tick = envelope["ts"]
            if envelope["kind"] == "log":
                scorer.push_log(dict(ts=tick, **envelope["event"]))
            elif envelope["kind"] == "tick" and tick >= start:
                yield scorer.score_tick(tick)

    decisions = 0
    with (export / "envelopes.jsonl").open(encoding="utf-8") as stream, (
        export / "scores.jsonl"
    ).open("w", encoding="utf-8") as output:
        actual = score(map(json.loads, stream))
        expected = score(iter_envelopes(expected_logs, scenario, run_id))
        for observed, oracle in zip(actual, expected, strict=True):
            if observed == oracle is None:
                continue
            if observed is None or oracle is None:
                raise ValueError("Delta and SQLite scorers differ on window presence")
            for variant, value in oracle["scores"].items():
                if not isclose(observed["scores"][variant], value, abs_tol=1e-6):
                    raise ValueError(f"Score differs at {oracle['timestamp']} for {variant}")
            for field in ("timestamp", "thresholds", "above_threshold", "experimental_prediction"):
                if observed.get(field) != oracle.get(field):
                    raise ValueError(f"Score metadata differs at {oracle['timestamp']}: {field}")
            assert set(observed["features"]) == set(FEATURE_NAMES)
            output.write(json.dumps(observed, allow_nan=False) + "\n")
            decisions += 1
    result = dict(run_id=run_id, logs=len(actual_logs), decisions=decisions, mismatches=0)
    write_json(report_path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("publish", "check"))
    parser.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACTS)
    parser.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap", default="127.0.0.1:29092")
    parser.add_argument("--load-count", type=int)
    args = parser.parse_args()
    if args.command == "publish":
        if args.load_count is not None and args.load_count <= 0:
            parser.error("--load-count must be positive")
        report = publish(args.artifacts, args.scenario, args.output, args.bootstrap, args.load_count)
    else:
        report = check(args.artifacts, args.scenario, args.output, args.output / "parity.json")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
