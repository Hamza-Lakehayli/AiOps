"""Prepare and read a deterministic held-out BGL replay scenario."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


DEFAULT_ARTIFACTS = Path(os.environ.get("DEMO_ARTIFACTS", "artifacts/logml"))
DEFAULT_SCENARIO = Path(os.environ.get("DEMO_SCENARIO", "artifacts/demo/scenario.json"))
FIXED_LOCATION = "R62-M0-NC-I:J18-U11"
FIXED_DECISION_UTC = "2005-11-23T03:24:00+00:00"
FIXED_EPISODE_UTC = "2005-11-23T03:31:31+00:00"
WINDOW_SECONDS = 1800
STEP_SECONDS = 60
HORIZON_SECONDS = 600
ACTIVITY_LOCATION = "R63-M0-N2-C:J11-U11"


def _epoch(value: str) -> int:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"Expected timezone-aware timestamp: {value}")
    return int(parsed.timestamp())


def _utc(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def _read_split_bounds(artifacts: Path) -> tuple[int, int]:
    splits = json.loads((artifacts / "splits.json").read_text(encoding="utf-8"))
    if splits.get("target") != "bgl_future_alert_episode":
        raise ValueError("Unexpected target in V1 split manifest")
    if splits.get("window_seconds") != WINDOW_SECONDS or splits.get("step_seconds") != STEP_SECONDS:
        raise ValueError("V1 window configuration does not match the demo")
    start, end = map(int, splits["bounds"]["test"])
    if end <= start:
        raise ValueError("Invalid test split bounds")
    return start, end


def _eligible_examples(artifacts: Path, split_start: int, split_end: int) -> list[dict[str, Any]]:
    examples: list[dict[str, Any]] = []
    with (artifacts / "predictions.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("variant") != "hybrid" or row.get("outcome") != "early_warning":
                continue
            if not row.get("timestamp_utc") or not row.get("target_episode_utc"):
                continue
            decision = _epoch(row["timestamp_utc"])
            episode = _epoch(row["target_episode_utc"])
            visible_start = decision - 5 * 60
            visible_end = ((episode + 59) // 60) * 60 + 2 * 60
            warmup_start = visible_start - WINDOW_SECONDS
            if not (
                split_start <= warmup_start < visible_start < decision < episode < visible_end <= split_end
            ):
                continue
            examples.append(
                {
                    "location": row["location"],
                    "decision_epoch": decision,
                    "episode_epoch": episode,
                    "warmup_start_epoch": warmup_start,
                    "visible_start_epoch": visible_start,
                    "visible_end_epoch": visible_end,
                }
            )
    examples.sort(key=lambda item: (item["decision_epoch"], item["location"]))
    return examples


def prepare_scenario(artifacts: Path = DEFAULT_ARTIFACTS, scenario_path: Path = DEFAULT_SCENARIO) -> dict[str, Any]:
    """Choose the fixed example when present, else the first valid frozen example."""
    artifacts, scenario_path = Path(artifacts), Path(scenario_path)
    split_start, split_end = _read_split_bounds(artifacts)
    examples = _eligible_examples(artifacts, split_start, split_end)
    fixed_decision, fixed_episode = _epoch(FIXED_DECISION_UTC), _epoch(FIXED_EPISODE_UTC)
    selected = next(
        (
            item
            for item in examples
            if item["location"] == FIXED_LOCATION
            and item["decision_epoch"] == fixed_decision
            and item["episode_epoch"] == fixed_episode
        ),
        None,
    )
    selection = "fixed-example"
    selection_reason = "V1 hybrid early-warning example selected for illustration; not a random sample."
    if selected is None:
        if not examples:
            raise ValueError("No held-out hybrid early-warning example has a full 30-minute test context")
        selected = examples[0]
        selection = "fallback-first-hybrid-example"
        selection_reason = (
            "Fixed illustrative row was absent; selected the first eligible hybrid early-warning "
            "row ordered by (decision timestamp, location)."
        )

    scenario = {
        "version": 1,
        "scenario_id": "bgl-test-r62-20051123" if selection == "fixed-example" else "bgl-test-fallback",
        "source": "Loghub BGL held-out test",
        "selection": selection,
        "selection_reason": selection_reason,
        "location": selected["location"],
        "test_start_epoch": split_start,
        "test_end_epoch_exclusive": split_end,
        "warmup_start_epoch": selected["warmup_start_epoch"],
        "visible_start_epoch": selected["visible_start_epoch"],
        "visible_end_epoch_exclusive": selected["visible_end_epoch"],
        "comparison_epoch": selected["decision_epoch"],
        "warmup_start_utc": _utc(selected["warmup_start_epoch"]),
        "visible_start_utc": _utc(selected["visible_start_epoch"]),
        "visible_end_utc": _utc(selected["visible_end_epoch"]),
        "comparison_utc": _utc(selected["decision_epoch"]),
        "window_seconds": WINDOW_SECONDS,
        "step_seconds": STEP_SECONDS,
        "horizon_seconds": HORIZON_SECONDS,
        "speed_multiplier": 60,
        "reference_policy": "episodes are read separately; never part of Kafka log/tick envelopes",
    }
    _save_scenario(scenario_path, scenario)
    return scenario


def _save_scenario(scenario_path: Path, scenario: dict[str, Any]) -> None:
    scenario_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = scenario_path.with_suffix(scenario_path.suffix + ".tmp")
    tmp.write_text(json.dumps(scenario, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(scenario_path)


def load_scenario(path: Path = DEFAULT_SCENARIO) -> dict[str, Any]:
    scenario = json.loads(Path(path).read_text(encoding="utf-8"))
    required = (
        "location",
        "warmup_start_epoch",
        "visible_start_epoch",
        "visible_end_epoch_exclusive",
        "comparison_epoch",
        "window_seconds",
        "step_seconds",
    )
    if any(key not in scenario for key in required):
        raise ValueError("Scenario file is missing required fields")
    return scenario


def prepare_replay_clip(artifacts: Path, scenario_path: Path, clip: str) -> dict[str, Any]:
    """Prepare a curated single-location excerpt of the held-out data."""
    if clip in ("extended", "progression"):
        location = FIXED_LOCATION
        start = _epoch("2005-11-24T00:11:00+00:00")
        speed, interval = 5, 0
    elif clip == "activity":
        location = ACTIVITY_LOCATION
        start = _epoch("2005-11-28T17:59:00+00:00")
        speed, interval = 60, 0.5
    else:
        raise ValueError(f"Unknown replay clip: {clip}")
    split_start, split_end = _read_split_bounds(artifacts)
    end = _epoch("2005-12-01T04:20:00+00:00") if clip == "extended" else start + 20 * 60
    warmup_start = start - WINDOW_SECONDS
    comparison = start + 120
    if not split_start <= warmup_start < end <= split_end:
        raise ValueError(f"The {clip} clip falls outside the held-out test split.")
    database = (artifacts / "bgl.sqlite").resolve()
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
        timestamps = [row[0] for row in db.execute(
            "SELECT ts FROM events WHERE location = ? AND ts >= ? AND ts < ? ORDER BY ts",
            (location, warmup_start, end),
        )]
    if not timestamps:
        raise ValueError(f"No BGL logs found for the {clip} clip.")
    scenario = {
        "version": 1,
        "scenario_id": f"bgl-test-{clip}",
        "source": "Loghub BGL held-out test",
        "selection": f"{clip}-clip",
        "location": location,
        "test_start_epoch": split_start,
        "test_end_epoch_exclusive": split_end,
        "warmup_start_epoch": warmup_start,
        "visible_start_epoch": start,
        "visible_end_epoch_exclusive": end,
        "comparison_epoch": comparison,
        "warmup_start_utc": _utc(warmup_start),
        "visible_start_utc": _utc(start),
        "visible_end_utc": _utc(end),
        "comparison_utc": _utc(comparison),
        "window_seconds": WINDOW_SECONDS,
        "step_seconds": STEP_SECONDS,
        "horizon_seconds": HORIZON_SECONDS,
        "speed_multiplier": speed,
        "log_interval_seconds": interval,
        "logs_total": len(timestamps),
    }
    if clip == "extended":
        scenario["visible_log_timestamps"] = [ts for ts in timestamps if ts >= start]
        scenario["quiet_gap_cap_seconds"] = 35
        scenario["log_interval_seconds"] = 0.75
    _save_scenario(scenario_path, scenario)
    return scenario


def iter_logs(artifacts: Path = DEFAULT_ARTIFACTS, scenario_path: Path = DEFAULT_SCENARIO) -> Iterator[dict[str, Any]]:
    """Yield only log fields from the read-only event table, in Kafka order."""
    scenario = load_scenario(scenario_path)
    database = (Path(artifacts) / "bgl.sqlite").resolve()
    uri = f"{database.as_uri()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        cursor = db.execute(
            """
            SELECT event_id, ts, location, level, component, message
            FROM events
            WHERE location = ? AND ts >= ? AND ts < ?
            ORDER BY ts, event_id
            """,
            (
                scenario["location"],
                scenario["warmup_start_epoch"],
                scenario["visible_end_epoch_exclusive"],
            ),
        )
        for event_id, ts, location, level, component, message in cursor:
            yield {
                "event_id": event_id,
                "ts": int(ts),
                "location": location,
                "level": level,
                "component": component,
                "message": message or "",
            }


def iter_references(
    artifacts: Path = DEFAULT_ARTIFACTS,
    scenario_path: Path = DEFAULT_SCENARIO,
) -> Iterator[dict[str, Any]]:
    """Yield reference episodes from the separate held-out episode file."""
    scenario = load_scenario(scenario_path)
    path = Path(artifacts) / "episodes.test.jsonl"
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            location, start, end, covered_5m, covered_30m = json.loads(line)
            if (
                location == scenario["location"]
                and scenario["visible_start_epoch"] <= start < scenario["visible_end_epoch_exclusive"]
            ):
                yield {
                    "location": location,
                    "start": int(start),
                    "end": int(end),
                    "covered_5m": bool(covered_5m),
                    "covered_30m": bool(covered_30m),
                }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare", help="write the fixed demo scenario")
    prepare.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACTS)
    prepare.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO)
    prepare.add_argument("--clip", choices=("extended", "progression", "activity", "early-warning"), default="extended")
    args = parser.parse_args(argv)
    try:
        if args.clip == "early-warning":
            scenario = prepare_scenario(args.artifacts, args.scenario)
        else:
            scenario = prepare_replay_clip(args.artifacts, args.scenario, args.clip)
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        print(f"SCENARIO_PREPARE_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": "SCENARIO_READY",
                "path": str(args.scenario),
                "selection": scenario["selection"],
                "location": scenario["location"],
                "warmup_start_utc": scenario["warmup_start_utc"],
                "visible_start_utc": scenario["visible_start_utc"],
                "visible_end_utc": scenario["visible_end_utc"],
                "comparison_utc": scenario["comparison_utc"],
                "contains_scores": False,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
