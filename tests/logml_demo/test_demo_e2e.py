"""Opt-in end-to-end proof for the real Kafka, scoring, and API path."""

import csv
import os
import time
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from logml.early_warning import replay
from logml_demo.api import create_app
from logml_demo.emitter import build_scenario
from logml_demo.scenario import DEFAULT_ARTIFACTS, DEFAULT_SCENARIO, iter_logs, iter_references, load_scenario
from logml_demo.service import RunService


REAL_KAFKA = os.environ.get("LOGML_DEMO_REAL_KAFKA") == "1"


def _wait_for(client, run_id, predicate, timeout=270.0, *, events=None):
    deadline = time.monotonic() + timeout
    latest = None
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        latest = response.json()
        if events is not None:
            _read_events(client, run_id, events)
        if predicate(latest):
            return latest
        if latest["state"] == "failed":
            raise AssertionError(f"run failed: {latest['error']}")
        time.sleep(0.2)
    raise AssertionError(f"run did not reach expected state; last snapshot: {latest}")


def _read_events(client, run_id, collected):
    after = collected[-1]["seq"] if collected else -1
    while True:
        response = client.get(f"/api/runs/{run_id}/events", params={"after": after, "limit": 200})
        assert response.status_code == 200, response.text
        page = response.json()
        assert page["resync_required"] is False
        batch = page["events"]
        collected.extend(batch)
        if batch:
            after = batch[-1]["seq"]
        if after >= page["latest_seq"] or not batch:
            return


def _frozen_scores(artifacts, location, timestamp):
    expected = {}
    with (artifacts / "predictions.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["location"] == location and row["timestamp_utc"] == timestamp:
                expected[row["variant"]] = float(row["score"])
    assert set(expected) == {"rule", "structured", "hybrid"}
    return expected


@pytest.mark.skipif(not REAL_KAFKA, reason="Set LOGML_DEMO_REAL_KAFKA=1 to require real Kafka")
def test_real_kafka_api_demo_scores_stop_and_restart(monkeypatch):
    artifacts = Path(DEFAULT_ARTIFACTS)
    scenario_path = Path(DEFAULT_SCENARIO)
    scenario = load_scenario(scenario_path)
    expected_logs = len(list(iter_logs(artifacts, scenario_path)))
    reference_starts = sorted(reference["start"] for reference in iter_references(artifacts, scenario_path))
    expected_scores = _frozen_scores(
        artifacts,
        scenario["location"],
        scenario["comparison_utc"],
    )

    # The test may read the offline trace to assert parity, but the runtime
    # service and scorer must never open it while processing a run.
    original_open = Path.open

    def forbid_live_csv(path, *args, **kwargs):
        if path.name == "predictions.csv":
            raise AssertionError("The live service attempted to open predictions.csv")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", forbid_live_csv)
    service = RunService(
        bootstrap=os.environ.get("DEMO_KAFKA_BOOTSTRAP", "127.0.0.1:29092"),
        artifacts=artifacts,
        scenario_path=scenario_path,
        # Check the real event order, scoring and restart without waiting through
        # two full presentation-length replays.
        speed_multiplier=16 if scenario["selection"] in {"extended-clip", "progression-clip"} else None,
    )

    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        # Full run: real producer -> Kafka -> consumer -> frozen live scorer -> API.
        started = client.post("/api/runs", json={})
        assert started.status_code == 202, started.text
        full_id = started.json()["run_id"]
        events = []
        full = _wait_for(client, full_id, lambda run: run["state"] == "completed", events=events)
        assert full["logs_sent"] == full["logs_consumed"] == expected_logs
        assert len(full["recent_logs"]) == min(200, expected_logs)
        assert sum(full["severity_counts"].values()) == expected_logs
        if scenario["selection"] == "activity-clip":
            assert full["logs_total"] == expected_logs == 112
            assert full["severity_counts"]["critical"] == 112
        assert full["decisions"] > 0

        log_events = [item for item in events if item["type"] == "log"]
        score_events = [item for item in events if item["type"] == "score"]
        reference_events = [item for item in events if item["type"] == "reference"]
        assert len(log_events) == expected_logs
        assert score_events
        reviews = [item["data"] for item in events if item["data"].get("suggested_action") == "review_location"]
        assert len(reviews) == full["simulated_reviews"]
        assert all(item["variant"] == "rule" and item["simulated_only"] for item in reviews)
        if (artifacts / "early-warning" / "manifest.json").is_file():
            expected_replay = {row["timestamp"]: row for row in replay(artifacts, scenario_path)}
            experimental = [event["data"] for event in score_events]
            assert len({row["experimental_prediction"]["score"] for row in experimental}) > 1
            for row in experimental:
                model = row["experimental_prediction"]
                expected = expected_replay[row["timestamp"]]
                assert model["score"] == pytest.approx(expected["scores"][model["model"]], abs=1e-6)
        assert [event["data"]["start"] for event in reference_events] == reference_starts
        if scenario["selection"] == "fixed-example":
            assert reference_events[0]["data"]["outcomes"]["hybrid"] == "anticipated"
        if scenario["selection"] in {"extended-clip", "progression-clip"}:
            assert [event["data"]["level"] for event in log_events[:5]] == ["INFO", "INFO", "INFO", "FATAL", "INFO"]
            early_warning = next(
                event for event in events
                if event["type"] == "simulated_warning" and event["data"]["variant"] == "hybrid"
            )
            fatal_log = log_events[3]
            assert log_events[0]["seq"] < early_warning["seq"] < fatal_log["seq"]
            assert early_warning["data"]["timestamp"] == scenario["comparison_epoch"]
            assert reference_events[0]["data"]["outcomes"]["hybrid"] == "anticipated"
            if scenario["selection"] == "extended-clip":
                assert full["logs_total"] == expected_logs == 35
                assert full["severity_counts"]["critical"] > 1
            else:
                assert full["severity_counts"]["critical"] == 1

        cursor = None
        for item in events:
            if item["type"] == "clock":
                cursor = item["data"]["cursor_epoch"]
            if item["type"] == "reference":
                assert cursor is not None and item["data"]["start"] <= cursor
            if item["type"] in {"log", "tick"}:
                assert "score" not in item["data"] and "category" not in item["data"]

        comparison = next(
            item["data"] for item in score_events
            if item["data"]["timestamp"] == scenario["comparison_epoch"]
        )
        for variant, score in expected_scores.items():
            assert abs(comparison["scores"][variant] - score) <= 1e-5

        # Stop a second real Kafka run after warm-up logs have been consumed.
        stopping = client.post("/api/runs", json={})
        assert stopping.status_code == 202, stopping.text
        stop_id = stopping.json()["run_id"]
        _wait_for(client, stop_id, lambda run: run["logs_consumed"] > 0)
        stopped = client.post(f"/api/runs/{stop_id}/stop", json={})
        assert stopped.status_code == 202, stopped.text
        stopped_run = _wait_for(client, stop_id, lambda run: run["state"] == "stopped")
        assert stopped_run["logs_consumed"] > 0

        # A new run is allowed after stop and must again finish through Kafka.
        restarted = client.post("/api/runs", json={})
        assert restarted.status_code == 202, restarted.text
        restarted_run = _wait_for(
            client,
            restarted.json()["run_id"],
            lambda run: run["state"] == "completed",
        )
        assert restarted_run["logs_sent"] == restarted_run["logs_consumed"] == expected_logs


@pytest.mark.skipif(not REAL_KAFKA, reason="Set LOGML_DEMO_REAL_KAFKA=1 to require real Kafka")
@pytest.mark.parametrize("mode", ("models", "full"))
def test_synthetic_replay_matches_emitter_through_real_kafka(mode):
    _, emitted, references = build_scenario()
    analyzed = []

    def controlled_model(window):
        analyzed.append(window.tick)
        return dict(status="valid", decision="abstain", reason="Fixture", evidence=[], seconds=0)

    def qwen_loader():
        assert mode == "full", "Quick mode touched the Qwen loader"
        return controlled_model

    service = RunService(speed_multiplier=180, qwen_loader=qwen_loader)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        response = client.post("/api/runs", json={"mode": mode, "source": "synthetic"})
        assert response.status_code == 202, response.text
        run = _wait_for(client, response.json()["run_id"], lambda r: (
            r["state"] == "completed" and not r["qwen_shadow"].get("busy")))
    assert run["logs_sent"] == run["logs_consumed"] == len(emitted)
    assert run["source"] == run["reference_type"] == "synthetic"
    for observed, expected in zip(run["recent_logs"], emitted, strict=True):
        assert observed["timestamp"] == expected["ts"]
        assert all(observed[field] == expected[field]
                   for field in ("event_id", "location", "level", "component", "message"))
        assert "reference_type" not in observed
    assert [row["start"] for row in run["references"]] == [row["start"] for row in references]
    if mode == "full":
        assert analyzed == [(row["ts"] // 60 + 1) * 60 for row in emitted]
        assert run["qwen_shadow"]["counters"]["lines_analyzed"] == len(emitted)
    else:
        assert run["qwen_shadow"]["status"] == "disabled"


@pytest.mark.skipif(not REAL_KAFKA, reason="Set LOGML_DEMO_REAL_KAFKA=1 to require real Kafka")
def test_bgl_full_queue_drains_after_kafka_with_controlled_inference():
    logs = list(iter_logs(DEFAULT_ARTIFACTS, DEFAULT_SCENARIO))
    first_later_ticks = sorted({(log["ts"] // 60 + 1) * 60 for log in logs})
    release = Event()
    attempted = []

    def controlled_model(window):
        assert release.wait(270), "Kafka did not complete while Qwen was waiting"
        attempted.append(window.tick)
        return dict(status="valid", decision="no_warning", reason="Fixture", evidence=[], seconds=0)

    service = RunService(speed_multiplier=80, consumer_join_timeout=240, qwen_loader=lambda: controlled_model)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        response = client.post("/api/runs", json={"mode": "full"})
        assert response.status_code == 202, response.text
        run_id = response.json()["run_id"]
        try:
            finished = _wait_for(client, run_id, lambda run: run["state"] == "completed")
            assert finished["qwen_shadow"]["busy"]
            assert finished["logs_consumed"] == 35 and finished["decisions"] == 773
        finally:
            release.set()
        drained = _wait_for(client, run_id, lambda run: not run["qwen_shadow"]["busy"])
    qwen = drained["qwen_shadow"]
    assert attempted == first_later_ticks and len(attempted) == 33
    assert qwen["counters"]["lines_queued"] == qwen["counters"]["lines_analyzed"] == 35
    assert qwen["counters"]["completed"] == 33
    assert qwen["history"][0]["late"] is True
    assert all(result["after_replay"] for result in qwen["history"])
