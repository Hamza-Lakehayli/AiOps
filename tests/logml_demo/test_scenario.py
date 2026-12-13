import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from logml_demo.scenario import iter_logs, iter_references, prepare_scenario


def _epoch(value):
    return int(datetime.fromisoformat(value).timestamp())


def _write_fixture(root: Path, examples):
    artifacts = root / "artifacts"
    artifacts.mkdir()
    (artifacts / "splits.json").write_text(
        json.dumps(
            {
                "target": "bgl_future_alert_episode",
                "window_seconds": 1800,
                "step_seconds": 60,
                "bounds": {"test": [1_132_680_000, 1_136_390_406]},
            }
        ),
        encoding="utf-8",
    )
    with (artifacts / "predictions.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "timestamp_utc",
                "location",
                "variant",
                "target_episode_utc",
                "outcome",
            ],
        )
        writer.writeheader()
        for row in examples:
            writer.writerow(row)
    return artifacts


def test_prepare_prefers_fixed_example_and_writes_no_score_or_label(tmp_path):
    artifacts = _write_fixture(
        tmp_path,
        [
            {
                "timestamp_utc": "2005-11-23T03:24:00+00:00",
                "location": "R62-M0-NC-I:J18-U11",
                "variant": "hybrid",
                "target_episode_utc": "2005-11-23T03:31:31+00:00",
                "outcome": "early_warning",
            },
            {
                "timestamp_utc": "2005-11-23T03:22:00+00:00",
                "location": "other",
                "variant": "hybrid",
                "target_episode_utc": "2005-11-23T03:25:00+00:00",
                "outcome": "early_warning",
            },
        ],
    )
    path = tmp_path / "scenario.json"
    result = prepare_scenario(artifacts, path)

    assert result["selection"] == "fixed-example"
    assert result["location"] == "R62-M0-NC-I:J18-U11"
    assert result["warmup_start_utc"] == "2005-11-23T02:49:00+00:00"
    assert result["visible_start_utc"] == "2005-11-23T03:19:00+00:00"
    assert result["visible_end_utc"] == "2005-11-23T03:34:00+00:00"
    assert result["comparison_utc"] == "2005-11-23T03:24:00+00:00"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert "score" not in saved and "target_episode" not in saved


def test_fallback_is_first_valid_example_in_timestamp_location_order(tmp_path):
    artifacts = _write_fixture(
        tmp_path,
        [
            {
                "timestamp_utc": "2005-11-23T04:03:00+00:00",
                "location": "Z",
                "variant": "hybrid",
                "target_episode_utc": "2005-11-23T04:04:01+00:00",
                "outcome": "early_warning",
            },
            {
                "timestamp_utc": "2005-11-23T04:03:00+00:00",
                "location": "A",
                "variant": "hybrid",
                "target_episode_utc": "2005-11-23T04:04:01+00:00",
                "outcome": "early_warning",
            },
            {
                "timestamp_utc": "2005-11-23T04:03:00+00:00",
                "location": "earlier-but-rule",
                "variant": "rule",
                "target_episode_utc": "2005-11-23T04:04:01+00:00",
                "outcome": "early_warning",
            },
        ],
    )

    result = prepare_scenario(artifacts, tmp_path / "scenario.json")
    assert result["selection"] == "fallback-first-hybrid-example"
    assert result["location"] == "A"
    assert result["visible_start_utc"] == "2005-11-23T03:58:00+00:00"
    assert result["visible_end_utc"] == "2005-11-23T04:07:00+00:00"


def test_log_and_reference_iterators_read_distinct_sources(tmp_path):
    artifacts = _write_fixture(
        tmp_path,
        [
            {
                "timestamp_utc": "2005-11-23T03:24:00+00:00",
                "location": "R62-M0-NC-I:J18-U11",
                "variant": "hybrid",
                "target_episode_utc": "2005-11-23T03:31:31+00:00",
                "outcome": "early_warning",
            }
        ],
    )
    scenario_path = tmp_path / "scenario.json"
    scenario = prepare_scenario(artifacts, scenario_path)
    with sqlite3.connect(artifacts / "bgl.sqlite") as db:
        db.execute(
            "CREATE TABLE events(event_id TEXT,ts INTEGER,location TEXT,level TEXT,component TEXT,message TEXT)"
        )
        db.execute("CREATE TABLE labels(event_id TEXT,ts INTEGER,location TEXT,category TEXT)")
        db.executemany(
            "INSERT INTO events VALUES (?,?,?,?,?,?)",
            [
                ("bgl:3", scenario["comparison_epoch"], scenario["location"], "INFO", "APP", "at tick"),
                ("bgl:2", scenario["comparison_epoch"] - 10, scenario["location"], "ERROR", "APP", "before"),
            ],
        )
        db.execute(
            "INSERT INTO labels VALUES (?,?,?,?)",
            ("bgl:4", _epoch("2005-11-23T03:31:31+00:00"), scenario["location"], "ALERT"),
        )
    (artifacts / "episodes.test.jsonl").write_text(
        json.dumps(
            [
                scenario["location"],
                _epoch("2005-11-23T03:31:31+00:00"),
                _epoch("2005-11-23T03:31:40+00:00"),
                True,
                True,
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    logs = list(iter_logs(artifacts, scenario_path))
    references = list(iter_references(artifacts, scenario_path))
    assert [log["event_id"] for log in logs] == ["bgl:2", "bgl:3"]
    assert all("category" not in log and "label" not in log and "score" not in log for log in logs)
    assert len(references) == 1
    assert references[0]["start"] == _epoch("2005-11-23T03:31:31+00:00")
