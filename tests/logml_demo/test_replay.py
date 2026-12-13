import json
import threading
import uuid
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from logml_demo.replay import EnvelopeValidator, create_run_topic, iter_envelopes, publish_run, topic_for_run


def test_topic_waits_for_broker_metadata_after_creation(monkeypatch):
    import confluent_kafka.admin

    run_id = "0" * 32
    topic = topic_for_run(run_id)
    admin = Mock()
    admin.create_topics.return_value = {topic: Mock()}
    admin.list_topics.side_effect = [
        SimpleNamespace(topics={}),
        SimpleNamespace(topics={topic: SimpleNamespace(error=None, partitions={
            0: SimpleNamespace(replicas=[1], isrs=[]),
        })}),
        SimpleNamespace(topics={topic: SimpleNamespace(error=None, partitions={
            0: SimpleNamespace(replicas=[1], isrs=[1]),
        })}),
    ]
    monkeypatch.setattr(confluent_kafka.admin, "AdminClient", lambda _: admin)
    assert create_run_topic("localhost:29092", run_id) == topic
    assert admin.list_topics.call_count == 3


def _fixture():
    run_id = uuid.uuid4().hex
    warmup = 1_700_000_040
    visible_start = warmup + 1800
    visible_end = visible_start + 120
    scenario = {
        "location": "R62-M0-NC-I:J18-U11",
        "warmup_start_epoch": warmup,
        "visible_start_epoch": visible_start,
        "visible_end_epoch_exclusive": visible_end,
        "step_seconds": 60,
    }
    logs = [
        {
            "event_id": "bgl:1",
            "ts": warmup,
            "location": scenario["location"],
            "level": "INFO",
            "component": "APP",
            "message": "first",
        },
        {
            "event_id": "bgl:2",
            "ts": visible_start,
            "location": scenario["location"],
            "level": "ERROR",
            "component": "APP",
            "message": "at tick",
        },
        {
            "event_id": "bgl:3",
            "ts": visible_start + 90,
            "location": scenario["location"],
            "level": "INFO",
            "component": "APP",
            "message": "later",
        },
    ]
    return run_id, scenario, logs


def test_topic_name_is_run_scoped_and_validated():
    run_id = "a" * 32
    assert topic_for_run(run_id) == f"bgl-demo-v1-{run_id}"
    with pytest.raises(ValueError):
        topic_for_run("not-a-uuid")


def test_ticks_precede_same_timestamp_logs_and_end_is_last():
    run_id, scenario, logs = _fixture()
    envelopes = list(iter_envelopes(logs, scenario, run_id))
    assert envelopes[0]["kind"] == "tick"
    assert envelopes[0]["ts"] == scenario["warmup_start_epoch"]
    at_visible_start = [e for e in envelopes if e["ts"] == scenario["visible_start_epoch"]]
    assert [e["kind"] for e in at_visible_start] == ["tick", "log"]
    assert envelopes[-2]["kind"] == "tick"
    assert envelopes[-2]["ts"] == scenario["visible_end_epoch_exclusive"]
    assert envelopes[-1]["kind"] == "end"
    assert [item["seq"] for item in envelopes] == list(range(len(envelopes)))
    assert all("label" not in item and "score" not in item for item in envelopes)
    assert all(
        not (item["kind"] == "log" and ("category" in item["event"] or "target" in item["event"]))
        for item in envelopes
    )


@pytest.mark.parametrize(("quiet_cap", "middle_tick_at", "end_at"), [(None, 2.0, 3.0), (30, 1.25, 1.5)])
def test_publisher_spaces_visible_logs_without_changing_event_order(
    monkeypatch, quiet_cap, middle_tick_at, end_at,
):
    run_id, scenario, logs = _fixture()
    logs[2]["ts"] = logs[1]["ts"]
    scenario.update(logs_total=3, log_interval_seconds=0.5)
    if quiet_cap is not None:
        scenario.update(quiet_gap_cap_seconds=quiet_cap, visible_log_timestamps=[logs[1]["ts"]] * 2)
    elapsed = 0.0
    sent = []

    class ReplayClock:
        def is_set(self):
            return False

        def wait(self, seconds):
            nonlocal elapsed
            elapsed += seconds
            return False

    class Producer:
        def __init__(self, _config):
            pass

        def produce(self, _topic, *, key, value, on_delivery):
            sent.append((elapsed, json.loads(value)))
            on_delivery(None, None)

        def poll(self, _timeout):
            pass

        def flush(self, _timeout):
            return 0

    monkeypatch.setattr("logml_demo.replay.time.monotonic", lambda: elapsed)
    result = publish_run("unused", topic_for_run(run_id), run_id, logs, scenario,
                         stop_event=ReplayClock(), producer_factory=Producer)
    assert result["acked_logs"] == 3
    assert [item for _, item in sent] == list(iter_envelopes(logs, scenario, run_id))
    assert [at for at, item in sent if item["kind"] == "log"] == [0.0, 0.0, 0.5]
    assert sent[-3][0] == pytest.approx(middle_tick_at)
    assert sent[-1][0] == pytest.approx(end_at)


def test_consumer_validator_rejects_gaps_wrong_run_and_hidden_target_fields():
    run_id, scenario, logs = _fixture()
    envelopes = list(iter_envelopes(logs, scenario, run_id))
    validator = EnvelopeValidator(
        run_id,
        scenario["location"],
        scenario["warmup_start_epoch"],
        scenario["visible_end_epoch_exclusive"],
    )
    for item in envelopes:
        assert validator.accept(json.dumps(item)) == item
    assert validator.summary()["completed"] is True
    assert validator.summary()["log_count"] == 3

    gap_validator = EnvelopeValidator(
        run_id,
        scenario["location"],
        scenario["warmup_start_epoch"],
        scenario["visible_end_epoch_exclusive"],
    )
    with pytest.raises(ValueError, match="sequence gap"):
        gap_validator.accept(json.dumps({**envelopes[0], "seq": 2}))

    wrong_run = EnvelopeValidator(
        run_id,
        scenario["location"],
        scenario["warmup_start_epoch"],
        scenario["visible_end_epoch_exclusive"],
    )
    with pytest.raises(ValueError, match="run_id mismatch"):
        wrong_run.accept(json.dumps({**envelopes[0], "run_id": "b" * 32}))

    hidden = next(item for item in envelopes if item["kind"] == "log")
    with pytest.raises(ValueError, match="unexpected fields"):
        EnvelopeValidator(
            run_id,
            scenario["location"],
            scenario["warmup_start_epoch"],
            scenario["visible_end_epoch_exclusive"],
        ).accept(
            json.dumps(
                {
                    **hidden,
                    "seq": 0,
                    "event": {**hidden["event"], "category": "ALERT"},
                }
            )
        )

    fractional_seq = EnvelopeValidator(
        run_id,
        scenario["location"],
        scenario["warmup_start_epoch"],
        scenario["visible_end_epoch_exclusive"],
    )
    with pytest.raises(ValueError, match="sequence gap"):
        fractional_seq.accept(json.dumps({**envelopes[0], "seq": 0.0}))


def test_validator_rejects_log_at_minute_boundary_before_its_tick():
    run_id, scenario, logs = _fixture()
    envelopes = list(iter_envelopes(logs, scenario, run_id))
    boundary = scenario["visible_start_epoch"]
    tick_index = next(i for i, item in enumerate(envelopes) if item["kind"] == "tick" and item["ts"] == boundary)
    log_index = next(i for i, item in enumerate(envelopes) if item["kind"] == "log" and item["ts"] == boundary)
    assert log_index == tick_index + 1
    reordered = list(envelopes)
    reordered[tick_index], reordered[log_index] = reordered[log_index], reordered[tick_index]
    reordered = [{**item, "seq": i} for i, item in enumerate(reordered)]

    validator = EnvelopeValidator(
        run_id,
        scenario["location"],
        scenario["warmup_start_epoch"],
        scenario["visible_end_epoch_exclusive"],
    )
    with pytest.raises(ValueError, match="Minute tick must precede"):
        for item in reordered:
            validator.accept(json.dumps(item))


def test_replay_rejects_unsorted_or_wrong_location_logs():
    run_id, scenario, logs = _fixture()
    with pytest.raises(ValueError, match="strictly ordered"):
        list(iter_envelopes([logs[1], logs[0]], scenario, run_id))
    with pytest.raises(ValueError, match="scenario location"):
        list(iter_envelopes([{**logs[0], "location": "other"}], scenario, run_id))


def test_stopped_consumer_returns_incomplete_summary():
    # The real Kafka lifecycle is covered by the opt-in integration test.
    stop = threading.Event()
    stop.set()

    class EmptyConsumer:
        def __init__(self, config):
            assert config["socket.timeout.ms"] <= 300_000
            self.closed = False

        def assign(self, _partitions):
            pass

        def poll(self, _timeout):
            return None

        def close(self):
            self.closed = True

    run_id, scenario, _ = _fixture()
    from logml_demo.replay import consume_run

    result = consume_run(
        "unused",
        topic_for_run(run_id),
        run_id,
        scenario,
        stop_event=stop,
        timeout=400,
        consumer_factory=EmptyConsumer,
    )
    assert result["completed"] is False
    assert result["stopped"] is True
    assert result["log_count"] == 0
