import os
import threading
import uuid

import pytest

from logml_demo.replay import consume_run, create_run_topic, iter_envelopes, publish_run, topic_for_run


def test_real_kafka_replay_round_trip():
    if os.environ.get("LOGML_DEMO_REAL_KAFKA") != "1":
        pytest.skip("Set LOGML_DEMO_REAL_KAFKA=1 to use a real Kafka broker")
    bootstrap = os.environ.get("DEMO_KAFKA_BOOTSTRAP", "127.0.0.1:29092")
    run_id = uuid.uuid4().hex
    topic = create_run_topic(bootstrap, run_id, timeout=20)
    assert topic == topic_for_run(run_id)

    warmup = 1_700_000_040
    visible_start = warmup + 1800
    visible_end = visible_start + 900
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
            "ts": warmup + 5,
            "location": scenario["location"],
            "level": "INFO",
            "component": "APP",
            "message": "pre-warm",
        },
        {
            "event_id": "bgl:2",
            "ts": visible_start,
            "location": scenario["location"],
            "level": "ERROR",
            "component": "APP",
            "message": "at boundary",
        },
        {
            "event_id": "bgl:3",
            "ts": visible_start + 90,
            "location": scenario["location"],
            "level": "INFO",
            "component": "APP",
            "message": "in clip",
        },
    ]
    expected = list(iter_envelopes(logs, scenario, run_id))
    consumed = []
    consumer_results = {}
    consumer_errors = []

    def run_consumer():
        try:
            consumer_results.update(
                consume_run(
                    bootstrap,
                    topic,
                    run_id,
                    scenario,
                    on_envelope=consumed.append,
                    timeout=30,
                )
            )
        except Exception as exc:  # surfaced in the test thread
            consumer_errors.append(exc)

    thread = threading.Thread(target=run_consumer, daemon=True)
    thread.start()
    produced = publish_run(
        bootstrap,
        topic,
        run_id,
        logs,
        scenario,
        speed_multiplier=60,
        timeout=20,
    )
    thread.join(timeout=35)
    assert not thread.is_alive(), "consumer did not finish after the end envelope"
    assert not consumer_errors, repr(consumer_errors)
    assert produced["completed"] is True
    assert produced["acked_logs"] == 3
    assert produced["acked_messages"] == len(expected)
    assert consumer_results["completed"] is True
    assert consumer_results["log_count"] == 3
    assert consumed == expected
