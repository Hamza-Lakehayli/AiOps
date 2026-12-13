import hashlib
import json
import queue
import threading
import time
from pathlib import Path

from fastapi.testclient import TestClient

from logml.windows import STEP
from logml_demo.api import create_app
from logml_demo.replay import iter_envelopes, topic_for_run
from logml_demo.scoring import FEATURE_NAMES
from logml_demo.service import TIMELINE_LIMIT, RunRecord, RunService


def _fixture_files(tmp_path: Path):
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir(parents=True)
    (artifacts / "bgl.sqlite").write_bytes(b"read-only fixture marker")
    (artifacts / "episodes.test.jsonl").write_text("", encoding="utf-8")
    report = {
        "target": "bgl_future_alert_episode",
        "target_semantics": "future BGL alert episode, not server crash",
        "test_period": {
            "start_utc": "2005-11-22T17:20:00+00:00",
            "end_utc": "2006-01-04T16:00:06+00:00",
        },
        "test_windows": 379243,
        "episodes_total": 1592,
        "episodes_eligible": 155,
        "variants": {
            name: {
                "pr_auc_average_precision": 0.01,
                "matched_episodes": matched,
                "episodes_eligible": 155,
                "episodes_total": 1592,
                "episode_recall_eligible": matched / 155,
                "episode_recall_all": matched / 1592,
                "false_notifications_per_location_day": 0.2,
                "median_lead_seconds": 120.0,
            }
            for name, matched in (("rule", 23), ("structured", 10), ("hybrid", 5))
        },
    }
    (artifacts / "report.json").write_text(json.dumps(report), encoding="utf-8")
    scenario_path = tmp_path / "scenario.json"
    warmup = 1_700_000_040
    visible_start = warmup + 1800
    visible_end = visible_start + 900
    scenario = {
        "location": "R62-M0-NC-I:J18-U11",
        "warmup_start_epoch": warmup,
        "visible_start_epoch": visible_start,
        "visible_end_epoch_exclusive": visible_end,
        "comparison_epoch": visible_start + 240,
        "window_seconds": 1800,
        "step_seconds": 60,
    }
    scenario_path.write_text(json.dumps(scenario), encoding="utf-8")
    logs = [
        {
            "event_id": "bgl:1",
            "ts": warmup + 10,
            "location": scenario["location"],
            "level": "INFO",
            "component": "APP",
            "message": "worker ready",
        },
        {
            "event_id": "bgl:2",
            "ts": visible_start + 30,
            "location": scenario["location"],
            "level": "ERROR",
            "component": "APP",
            "message": "slow queue",
        },
    ]
    references = [
        {
            "location": scenario["location"],
            "start": visible_start + 121,
            "end": visible_start + 150,
            "covered_5m": True,
            "covered_30m": True,
        }
    ]
    return artifacts, scenario_path, scenario, logs, references


class FakeScorer:
    def __init__(self, location):
        self.location = location
        self.logs = []
        self.scored_ticks = []

    def push_log(self, event):
        self.logs.append(event)

    def score_tick(self, timestamp):
        self.scored_ticks.append(timestamp)
        if not self.logs:
            return None
        scores = {"rule": 0.5, "structured": 0.6, "hybrid": 0.9}
        thresholds = {"rule": 0.2, "structured": 0.2, "hybrid": 0.2}
        return {
            "timestamp": timestamp,
            "features": {"n_logs": len(self.logs)},
            "scores": scores,
            "thresholds": thresholds,
            "above_threshold": {name: True for name in scores},
            "horizon_seconds": 600,
        }


class FakeTransport:
    def __init__(self):
        self.queues = {}
        self.block_first = False
        self.started = threading.Event()
        self.release = threading.Event()

    def probe(self, _bootstrap, timeout=3.0):
        return {"cluster_id": "test-cluster", "topic": "probe-topic", "timeout": timeout}

    def create_topic(self, _bootstrap, run_id, timeout=15.0):
        topic = topic_for_run(run_id)
        self.queues[topic] = queue.Queue()
        return topic

    def publish(self, _bootstrap, topic, run_id, logs, scenario, *, stop_event, on_ack, **_kwargs):
        sent = consumed = 0
        completed = False
        for envelope in iter_envelopes(logs, scenario, run_id):
            if self.block_first and envelope["seq"] == 0:
                self.started.set()
                self.release.wait(timeout=3)
                if stop_event.is_set():
                    return {"completed": False, "stopped": True, "acked_logs": sent, "acked_messages": 0}
            if stop_event.is_set():
                break
            self.queues[topic].put(envelope)
            on_ack(envelope)
            consumed += 1
            if envelope["kind"] == "log":
                sent += 1
            if envelope["kind"] == "end":
                completed = True
        return {
            "completed": completed,
            "stopped": stop_event.is_set() and not completed,
            "acked_logs": sent,
            "acked_messages": consumed,
        }

    def consume(self, _bootstrap, topic, _run_id, _scenario, *, stop_event, on_envelope, **_kwargs):
        logs = ticks = 0
        while True:
            try:
                envelope = self.queues[topic].get(timeout=0.02)
            except queue.Empty:
                if stop_event.is_set():
                    return {"completed": False, "stopped": True, "log_count": logs, "tick_count": ticks}
                continue
            on_envelope(envelope)
            if envelope["kind"] == "log":
                logs += 1
            elif envelope["kind"] == "tick":
                ticks += 1
            elif envelope["kind"] == "end":
                return {"completed": True, "log_count": logs, "tick_count": ticks}


def _service(tmp_path, *, transport=None, probe=None):
    artifacts, scenario_path, scenario, logs, references = _fixture_files(tmp_path)
    transport = transport or FakeTransport()
    scorers = []

    def load_scorer(_artifacts, *, location):
        scorer = FakeScorer(location)
        scorers.append(scorer)
        return scorer

    service = RunService(
        bootstrap="127.0.0.1:29092",
        artifacts=artifacts,
        scenario_path=scenario_path,
        broker_probe=probe or transport.probe,
        scorer_loader=load_scorer,
        topic_creator=transport.create_topic,
        logs_factory=lambda *_args: iter(logs),
        references_factory=lambda *_args: list(references),
        publisher=transport.publish,
        consumer=transport.consume,
        speed_multiplier=100_000,
        consumer_join_timeout=2,
    )
    return service, transport, scorers


def _wait_for_terminal(client, run_id, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        run = response.json()
        if run["state"] in {"completed", "stopped", "failed"}:
            return run
        time.sleep(0.01)
    raise AssertionError("run did not reach a terminal state")


def test_api_consumes_before_scoring_and_reveals_reference_at_cursor(tmp_path):
    service, _transport, scorers = _service(tmp_path)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["can_simulate"] is True
        assert client.get("/api/runs/current").json() == {"run": None}
        assert client.get("/api/benchmark").json()["variants"]["hybrid"]["matched_episodes"] == 5

        started = client.post("/api/runs", json={})
        assert started.status_code == 202
        run_id = started.json()["run_id"]
        run = _wait_for_terminal(client, run_id)
        assert run["state"] == "completed"
        assert run["logs_sent"] == run["logs_consumed"] == 2
        assert run["severity_counts"] == {"info": 1, "warning": 0, "error": 1, "critical": 0, "unknown": 0}
        assert run["decisions"] > 0
        assert scorers and scorers[0].scored_ticks
        assert run["prediction"]["status"] == "scored"
        assert run["prediction"]["timestamp"] == run["cursor_epoch"]
        assert run["prediction"]["model"]["model"] == "hybrid_v1"
        assert run["episodes_after_early_review"] == 1
        assert run["references"][0]["review_lead_seconds"] == 121

        result = client.get(f"/api/runs/{run_id}/events?after=-1")
        assert result.status_code == 200
        events = result.json()["events"]
        cursor = None
        for event in events:
            if event["type"] == "clock":
                cursor = event["data"]["cursor_epoch"]
            if event["type"] == "reference":
                assert cursor is not None
                assert event["data"]["start"] <= cursor
                assert event["data"]["outcomes"]["hybrid"] == "anticipated"
        score_events = [event for event in events if event["type"] == "score"]
        assert score_events
        warmup_log, visible_log = run["recent_logs"]
        assert warmup_log["score_state"] == "warmup"
        assert visible_log["score_state"] == "scored"
        assert visible_log["decision"]["timestamp"] == run["visible_start_epoch"] + STEP
        assert client.get("/api/runs/current").json()["run"]["recent_logs"] == run["recent_logs"]
        for event in events:
            if event["type"] == "log":
                assert set(event["data"]) == {"timestamp", "location", "level", "severity", "component", "message"}
        reviews = [event["data"] for event in events if event["data"].get("suggested_action") == "review_location"]
        assert len(reviews) == run["simulated_reviews"] > 0
        assert all(event["variant"] == "rule" and event["simulated_only"] for event in reviews)
        assert all(b["timestamp"] - a["timestamp"] >= 300 for a, b in zip(reviews, reviews[1:]))
        consumed_log_seq = min(event["seq"] for event in events if event["type"] == "log")
        first_score_seq = min(event["seq"] for event in score_events)
        assert first_score_seq > consumed_log_seq


def test_monitor_uses_only_rule_for_sqlite_and_delta(tmp_path, monkeypatch):
    import logml_demo.scoring as scoring

    def reject(*_args, **_kwargs):
        raise AssertionError("Monitoring tried to load an unrelated model")

    for name in ("load_encoder", "_load_verified_model", "load_frozen"):
        monkeypatch.setattr(scoring, name, reject)
    service, _, _ = _service(tmp_path)
    service._scorer_loader = service._qwen_loader = reject
    scenario = json.loads(service.scenario_path.read_text(encoding="utf-8"))
    logs = list(service._logs_factory())
    scenario["logs_total"] = len(logs)
    service.scenario_path.write_text(json.dumps(scenario), encoding="utf-8")
    manifest = dict(status="trained", target="bgl_future_alert_episode", feature_names=FEATURE_NAMES,
                    validation_thresholds={"rule": {"threshold": 1.0}})
    (service.artifacts / "frozen_model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    exported = tmp_path / "export"
    exported.mkdir()
    source_run = "0" * 32
    envelopes = "".join(json.dumps(row) + "\n" for row in iter_envelopes(logs, scenario, source_run)).encode()
    (exported / "envelopes.jsonl").write_bytes(envelopes)
    (exported / "manifest.json").write_text(json.dumps(dict(
        version=1, source="delta-silver", run_id=source_run,
        sha256=hashlib.sha256(envelopes).hexdigest(), scenario=scenario)), encoding="utf-8")
    service._delta_export = str(exported)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        health = client.get("/api/health").json()
        assert health["can_monitor"] and health["can_monitor_delta"]
        assert client.post("/api/runs", json={"mode": "monitor", "source": "synthetic"}).status_code == 422
        for source in ("bgl", "delta"):
            response = client.post("/api/runs", json={"mode": "monitor", "source": source})
            assert response.status_code == 202, response.text
            run = _wait_for_terminal(client, response.json()["run_id"])
            assert run["source"] == source and run["mode"] == "monitor"
            assert run["state"] == "completed", run["error"]
            assert run["logs_consumed"] == 2 and run["decisions"] > 0
            assert run["prediction"]["model"] is None
            assert run["qwen_shadow"] == {"status": "disabled"}
            assert set(run["warning_timing"]["by_variant"]) == {"rule"}
            assert set(run["references"][0]["outcomes"]) == {"rule"}
            assert all(set(row["scores"]) == {"rule"} for row in run["timeline"])
            reviews = [item["timestamp"] for item in run["rule_reviews"]]
            assert len(reviews) == run["simulated_reviews"] > 0
            assert all(later - earlier >= 300 for earlier, later in zip(reviews, reviews[1:]))
            service._logs_factory = reject
            (service.artifacts / "bgl.sqlite").unlink(missing_ok=True)
        (service.artifacts / "frozen_model_manifest.json").unlink()
        assert not client.get("/api/health").json()["can_monitor_delta"]
        assert client.post("/api/runs", json={"mode": "monitor", "source": "delta"}).status_code == 503


def test_monitor_resync_after_event_history_expires(tmp_path):
    from logml_demo.service import EVENT_LIMIT

    service, _, _ = _service(tmp_path)
    scenario = json.loads(service.scenario_path.read_text(encoding="utf-8"))
    run = RunRecord("monitor", "topic", scenario, mode="monitor")
    service._last = run
    for tick in range(EVENT_LIMIT + 10):
        service._append(run, "clock", {"cursor_epoch": tick})
    service._set_state(run, "completed")
    stale = service.get_events(run.run_id, -1)
    assert stale["resync_required"] and stale["oldest_seq"] > 0
    snapshot = service.current()["run"]
    assert snapshot["state"] == "completed" and snapshot["mode"] == "monitor"
    assert list(snapshot["warning_timing"]["by_variant"]) == ["rule"]
    assert not service.get_events(run.run_id, stale["oldest_seq"] - 1)["resync_required"]


def test_per_log_decision_uses_strictly_later_tick_and_outlives_timeline(tmp_path):
    service, _transport, _scorers = _service(tmp_path)
    scenario = json.loads(service.scenario_path.read_text(encoding="utf-8"))
    start = scenario["visible_start_epoch"]
    run = RunRecord("fixture", "fixture", scenario)
    experimental = {"model": "recent", "score": 0.25, "threshold": None, "above_threshold": False}

    class ExperimentalScorer(FakeScorer):
        def score_tick(self, timestamp):
            if timestamp == start + 2 * STEP:
                return None
            result = super().score_tick(timestamp)
            return {**result, "experimental_prediction": experimental} if result else None

    scorer = ExperimentalScorer(scenario["location"])

    def log(event_id, timestamp):
        service._on_consumed(run, scorer, {"kind": "log", "ts": timestamp, "event": {
            "event_id": event_id, "location": scenario["location"], "level": "INFO",
            "component": "APP", "message": "identical message",
        }})

    def tick(timestamp):
        service._on_consumed(run, scorer, {"kind": "tick", "ts": timestamp})

    log("warmup", start - 1)
    tick(start)
    log("first", start)
    log("second", start)
    before = service._snapshot(run)["recent_logs"]
    assert [row["score_state"] for row in before] == ["warmup", "pending", "pending"]
    tick(start + STEP)
    rows = service._snapshot(run)["recent_logs"]
    assert [row["score_state"] for row in rows] == ["warmup", "scored", "scored"]
    assert [row["event_id"] for row in rows] == ["warmup", "first", "second"]
    decision = rows[1]["decision"]
    assert decision == rows[2]["decision"] == {
        "timestamp": start + STEP,
        "scores": run.timeline[-1]["scores"],
        "thresholds": run.timeline[-1]["thresholds"],
        "experimental_prediction": experimental,
    }
    assert before[1]["score_state"] == "pending" and "decision" not in before[1]

    log("no-score", start + STEP + 1)
    tick(start + 2 * STEP)
    for offset in range(3, TIMELINE_LIMIT + 4):
        tick(start + offset * STEP)
    retained = service._snapshot(run)
    assert decision["timestamp"] < retained["timeline"][0]["timestamp"]
    assert retained["recent_logs"][1]["decision"] == decision
    unscored = retained["recent_logs"][-1]
    assert unscored["score_state"] == "unscored"
    assert unscored["decision"] == {"timestamp": start + 2 * STEP}

    log("pending-at-stop", run.cursor_epoch + 1)
    pending = service._snapshot(run)
    assert pending["recent_logs"][-1]["score_state"] == "pending"
    for state in ("stopped", "failed"):
        service._set_state(run, state)
        terminal = service._snapshot(run)
        assert terminal["logs_consumed"] == pending["logs_consumed"]
        assert terminal["recent_logs"][:-1] == pending["recent_logs"][:-1]
        assert terminal["recent_logs"][-1] == {**pending["recent_logs"][-1], "score_state": "unscored"}


def test_api_rejects_cross_origin_and_unavailable_broker(tmp_path):
    service, _transport, _scorers = _service(tmp_path)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        cross_origin = client.post(
            "/api/runs",
            json={},
            headers={"origin": "http://evil.example"},
        )
        assert cross_origin.status_code == 403
        content_type = client.post("/api/runs", content="{}")
        assert content_type.status_code == 415

    unavailable, _transport, _scorers = _service(tmp_path / "offline", probe=lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline")))
    with TestClient(create_app(unavailable), base_url="http://127.0.0.1:8765") as client:
        response = client.post("/api/runs", json={})
        assert response.status_code == 503
        assert "Kafka indisponible" in response.json()["detail"]


def test_run_mode_is_per_run_and_quick_never_loads_qwen(tmp_path, monkeypatch):
    import sys

    monkeypatch.delenv("LOGML_DEMO_QWEN", raising=False)
    attempted = threading.Event()

    class ControlledTransport(FakeTransport):
        wait_for_full = False

        def consume(self, *args, on_envelope, **kwargs):
            def handle(envelope):
                on_envelope(envelope)
                scenario = args[-1]
                if (self.wait_for_full and envelope["kind"] == "tick"
                        and envelope["ts"] == scenario["visible_start_epoch"] + STEP):
                    assert attempted.wait(2)

            return super().consume(*args, on_envelope=handle, **kwargs)

    service, transport, _scorers = _service(tmp_path, transport=ControlledTransport())

    def unavailable():
        attempted.set()
        raise ConnectionError("offline fixture")

    service._qwen_loader = unavailable
    imported_before = "logml_demo.qwen_worker" in sys.modules
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        assert client.get("/api/health").json()["qwen_full_allowed"]
        for invalid in ([], {"mode": "all"}, {"mode": []}, {"mode": "full", "extra": True}):
            assert client.post("/api/runs", json=invalid).status_code == 422
        quick = client.post("/api/runs", json={}).json()
        quick = _wait_for_terminal(client, quick["run_id"])
        assert quick["mode"] == "models" and quick["qwen_shadow"] == {"status": "disabled"}
        assert not attempted.is_set()
        assert ("logml_demo.qwen_worker" in sys.modules) == imported_before
        transport.wait_for_full = True
        full = client.post("/api/runs", json={"mode": "full"}).json()
        assert full["mode"] == "full"
        assert attempted.wait(2)
        finished = _wait_for_terminal(client, full["run_id"])
        deadline = time.monotonic() + 2
        while finished["qwen_shadow"]["busy"] and time.monotonic() < deadline:
            finished = client.get(f"/api/runs/{full['run_id']}").json()
            time.sleep(0.01)
        assert finished["mode"] == "full" and finished["qwen_shadow"]["status"] == "unavailable"
        assert finished["logs_consumed"] == quick["logs_consumed"] and finished["timeline"] == quick["timeline"]
        transport.wait_for_full = False
        restarted = client.post("/api/runs", json={"mode": "models"}).json()
        assert restarted["qwen_shadow"] == {"status": "disabled"}
        assert client.get("/api/runs/current").json()["run"]["mode"] == "models"
        assert _wait_for_terminal(client, restarted["run_id"])["state"] == "completed"


def test_can_stop_qwen_backlog_after_kafka_completion(tmp_path, monkeypatch):
    monkeypatch.delenv("LOGML_DEMO_QWEN", raising=False)
    service, _transport, _scorers = _service(tmp_path)
    entered, release = threading.Event(), threading.Event()

    def infer(_window):
        entered.set()
        release.wait(5)
        return dict(status="valid", decision="no_warning", evidence=[], seconds=1)

    service._qwen_loader = lambda: infer
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        try:
            run_id = client.post("/api/runs", json={"mode": "full"}).json()["run_id"]
            assert entered.wait(2)
            finished = _wait_for_terminal(client, run_id)
            assert finished["state"] == "completed" and finished["qwen_shadow"]["busy"]
            assert client.get("/api/runs/current").json()["run"]["qwen_shadow"]["busy"]
            assert client.post("/api/runs", json={}).status_code == 409
            stopped = client.post(f"/api/runs/{run_id}/stop", json={}).json()
            assert stopped["state"] == "completed"
            assert stopped["qwen_shadow"]["status"] == "stopped"
            assert not stopped["qwen_shadow"]["busy"]
            assert client.post("/api/runs", json={}).status_code == 202
        finally:
            release.set()


def test_synthetic_run_does_not_read_bgl_inputs(tmp_path):
    service, _transport, _scorers = _service(tmp_path)

    def reject(*_):
        raise AssertionError("Synthetic replay should not read the BGL inputs")

    service._logs_factory = reject
    service._references_factory = reject
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        assert client.post("/api/runs", json={"source": "bgl", "scenario": "healthy"}).status_code == 422
        assert client.post("/api/runs", json={"source": "synthetic", "scenario": "../invalid"}).status_code == 422
        response = client.post("/api/runs", json={"source": "synthetic", "scenario": "degradation-with-incident"})
        assert response.status_code == 202
        finished = _wait_for_terminal(client, response.json()["run_id"])
        assert finished["state"] == "completed"
        assert finished["source"] == finished["reference_type"] == "synthetic"
        assert finished["logs_consumed"] == 30 and len(finished["references"]) == 1
        assert not any("reference_type" in row for row in finished["recent_logs"])


def test_stop_conflict_and_restart_are_bounded(tmp_path):
    transport = FakeTransport()
    transport.block_first = True
    service, transport, _scorers = _service(tmp_path, transport=transport)
    with TestClient(create_app(service), base_url="http://127.0.0.1:8765") as client:
        started = client.post("/api/runs", json={})
        assert started.status_code == 202
        assert started.json()["simulated_reviews"] == 0
        assert started.json()["prediction"] is None
        run_id = started.json()["run_id"]
        assert transport.started.wait(timeout=2)
        conflict = client.post("/api/runs", json={})
        assert conflict.status_code == 409

        stopped = client.post(f"/api/runs/{run_id}/stop", json={})
        assert stopped.status_code == 202
        transport.release.set()
        assert _wait_for_terminal(client, run_id)["state"] == "stopped"

        transport.block_first = False
        restarted = client.post("/api/runs", json={})
        assert restarted.status_code == 202
        assert restarted.json()["recent_logs"] == []
        restarted_run = _wait_for_terminal(client, restarted.json()["run_id"])
        assert restarted_run["state"] == "completed"

        for index in range(1100):
            service._append(service._last, "test", {"index": index})
        events = client.get(f"/api/runs/{restarted_run['run_id']}/events?after=-1").json()
        assert events["resync_required"] is True
