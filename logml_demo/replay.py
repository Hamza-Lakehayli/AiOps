"""Ordered Kafka transport for the bounded BGL demo replay."""

from __future__ import annotations

import json
import re
import threading
import time
from bisect import bisect_right
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from .broker import wait_for_topic


RUN_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
EVENT_KEYS = {"event_id", "location", "level", "component", "message"}
BASE_KEYS = {"v", "run_id", "seq", "kind", "ts"}
TERMINAL_STATES = {"completed", "stopped"}


def _replay_segments(scenario: dict[str, Any], speed_multiplier: float):
    """Map historical timestamps to wall-clock offsets without dropping quiet-period ticks."""
    start = scenario["visible_start_epoch"]
    end = scenario["visible_end_epoch_exclusive"]
    cap = scenario.get("quiet_gap_cap_seconds")
    log_times = scenario.get("visible_log_timestamps", ())
    anchors = [start, end]
    if cap is not None:
        anchors = sorted({start, end, *(ts for ts in log_times if start < ts < end)})
    offsets = [0.0]
    for left, right in zip(anchors, anchors[1:]):
        gap = right - left
        offsets.append(offsets[-1] + min(gap, cap if cap is not None else gap) / speed_multiplier)
    return anchors, offsets


def replay_duration_seconds(scenario: dict[str, Any], speed_multiplier: float) -> float:
    if scenario.get("continuous"):
        return scenario["logs_total"]/scenario["pacer"].rate+(scenario["visible_end_epoch_exclusive"]-
                scenario["visible_start_epoch"])/3600
    _, offsets = _replay_segments(scenario, speed_multiplier)
    log_times = scenario.get("visible_log_timestamps")
    log_count = len(log_times) if log_times is not None else scenario.get("logs_total", 0)
    return offsets[-1] + log_count * scenario.get("log_interval_seconds", 0)


def topic_for_run(run_id: str) -> str:
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("run_id must be a lowercase UUID hex string")
    return f"bgl-demo-v1-{run_id}"


def iter_envelopes(
    logs: Iterable[dict[str, Any]],
    scenario: dict[str, Any],
    run_id: str,
) -> Iterator[dict[str, Any]]:
    """Merge minute ticks and ordered logs; ticks precede logs at their timestamp."""
    topic_for_run(run_id)
    warmup_start = int(scenario["warmup_start_epoch"])
    visible_start = int(scenario["visible_start_epoch"])
    visible_end = int(scenario["visible_end_epoch_exclusive"])
    step = int(scenario.get("step_seconds", 60))
    location = scenario["location"]
    continuous = scenario.get("continuous",False)
    if step != 60 or warmup_start%step or visible_start%step or not continuous and visible_end%step:
        raise ValueError("Scenario timestamps must be aligned to the 60-second replay step")
    if not (warmup_start==visible_start<visible_end if continuous else warmup_start<visible_start<visible_end):
        raise ValueError("Invalid replay scenario time bounds")

    sequence = 0
    next_tick = warmup_start
    previous_log: tuple[int, str] | None = None
    if continuous:
        if scenario.get("last_tick") is not None:
            next_tick = scenario["last_tick"]+step
        if scenario.get("last_key"):
            previous_log = tuple(scenario["last_key"])

    def envelope(kind: str, ts: int, event: dict[str, Any] | None = None) -> dict[str, Any]:
        nonlocal sequence
        item: dict[str, Any] = {
            "v": 1,
            "run_id": run_id,
            "seq": sequence,
            "kind": kind,
            "ts": ts,
        }
        if event is not None:
            item["event"] = event
        sequence += 1
        return item

    for row in logs:
        ts = int(row["ts"])
        event_id = str(row["event_id"])
        if not warmup_start <= ts < visible_end:
            raise ValueError(f"Log {event_id} is outside the selected replay interval")
        if not continuous and row["location"] != location:
            raise ValueError(f"Log {event_id} is outside the selected scenario location")
        key = (ts, event_id)
        if previous_log is not None and key <= previous_log:
            raise ValueError("Logs must be strictly ordered by (timestamp, event_id)")
        previous_log = key
        event = {
            "event_id": event_id,
            "location": str(row["location"]),
            "level": str(row["level"]),
            "component": str(row["component"]),
            "message": str(row["message"] or ""),
        }
        if set(event) != EVENT_KEYS:
            raise ValueError("Unexpected BGL log event shape")

        while next_tick <= ts and next_tick <= visible_end:
            yield envelope("tick", next_tick)
            next_tick += step
        yield envelope("log", ts, event)

    while next_tick < visible_end or not continuous and next_tick == visible_end:
        yield envelope("tick", next_tick)
        next_tick += step
    yield envelope("end", visible_end)


def create_run_topic(bootstrap: str, run_id: str, timeout: float = 15.0) -> str:
    """Create and verify the run's isolated one-partition topic."""
    from confluent_kafka.admin import AdminClient, NewTopic

    topic = topic_for_run(run_id)
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    admin = AdminClient(
        {
            "bootstrap.servers": bootstrap,
            "socket.timeout.ms": max(1000, int(timeout * 1000)),
            "request.timeout.ms": max(1000, int(timeout * 1000)),
        }
    )
    futures = admin.create_topics(
        [
            NewTopic(
                topic,
                num_partitions=1,
                replication_factor=1,
                config={"retention.ms": "3600000", "segment.ms": "300000"},
            )
        ],
        request_timeout=max(1, int(timeout)),
    )
    futures[topic].result(timeout=timeout)
    wait_for_topic(admin, topic, timeout)
    return topic


def publish_run(
    bootstrap: str,
    topic: str,
    run_id: str,
    logs: Iterable[dict[str, Any]],
    scenario: dict[str, Any],
    *,
    stop_event: threading.Event | None = None,
    on_ack: Callable[[dict[str, Any]], None] | None = None,
    speed_multiplier: float = 60.0,
    timeout: float = 10.0,
    producer_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Publish in event order, with optional extra time to read each visible log."""
    from confluent_kafka import Producer

    topic_for_run(run_id)
    if topic != topic_for_run(run_id):
        raise ValueError("Run topic does not match run_id")
    if speed_multiplier <= 0 or timeout <= 0:
        raise ValueError("speed_multiplier and timeout must be positive")
    stop_event = stop_event or threading.Event()
    producer_factory = producer_factory or Producer
    producer = producer_factory(
        {
            "bootstrap.servers": bootstrap,
            "enable.idempotence": True,
            "acks": "all",
            "message.timeout.ms": max(1000, int(timeout * 1000)),
            "socket.timeout.ms": max(1000, int(timeout * 1000)),
        }
    )
    delivery_errors: list[str] = []
    acked_messages = 0
    acked_logs = 0
    completed = False
    visible_start = int(scenario["visible_start_epoch"])
    wall_origin: float | None = None
    log_interval = scenario.get("log_interval_seconds", 0)
    presentation_delay = 0.0
    anchors, offsets = _replay_segments(scenario, speed_multiplier)
    deadline = time.monotonic() + timeout + replay_duration_seconds(scenario, speed_multiplier)

    def delivery_callback(envelope: dict[str, Any]) -> Callable[[Any, Any], None]:
        def on_delivery(error: Any, _message: Any) -> None:
            nonlocal acked_messages, acked_logs
            if error is not None:
                delivery_errors.append(str(error))
                return
            acked_messages += 1
            if envelope["kind"] == "log":
                acked_logs += 1
            if on_ack is not None:
                on_ack(envelope)

        return on_delivery

    for envelope in iter_envelopes(logs, scenario, run_id):
        if stop_event.is_set():
            break
        ts = int(envelope["ts"])
        if scenario.get("continuous"):
            if not scenario["pacer"].wait(envelope,stop_event,producer.poll):
                break
            deadline = time.monotonic()+timeout
        elif ts >= visible_start:
            if wall_origin is None:
                wall_origin = time.monotonic()
            segment = min(bisect_right(anchors, ts) - 1, len(anchors) - 2)
            fraction = (ts - anchors[segment]) / (anchors[segment + 1] - anchors[segment])
            offset = offsets[segment] + fraction * (offsets[segment + 1] - offsets[segment])
            due = wall_origin + offset + presentation_delay
            delay = max(0.0, due - time.monotonic())
            if delay and stop_event.wait(delay):
                break

        encoded = json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        while True:
            try:
                producer.produce(
                    topic,
                    key=f"{run_id}:{envelope['seq']}".encode("ascii"),
                    value=encoded,
                    on_delivery=delivery_callback(envelope),
                )
                break
            except BufferError:
                if stop_event.is_set():
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Kafka producer queue did not clear before timeout")
                producer.poll(min(0.1, remaining))
        else:
            break
        producer.poll(0)
        if delivery_errors:
            raise RuntimeError(f"Kafka delivery failed: {delivery_errors[0]}")
        if envelope["kind"] == "log" and ts >= visible_start:
            presentation_delay += log_interval
        if envelope["kind"] == "end":
            completed = True

    remaining = max(0.0, deadline - time.monotonic())
    pending = producer.flush(remaining)
    if pending:
        raise TimeoutError(f"Kafka producer has {pending} unacknowledged message(s)")
    if delivery_errors:
        raise RuntimeError(f"Kafka delivery failed: {delivery_errors[0]}")

    return {
        "completed": completed,
        "stopped": stop_event.is_set() and not completed,
        "acked_messages": acked_messages,
        "acked_logs": acked_logs,
        "last_seq": acked_messages - 1 if acked_messages else None,
    }


class EnvelopeValidator:
    """Validate order, shape, and run isolation before a consumer sees an envelope."""

    def __init__(
        self,
        run_id: str,
        location: str,
        warmup_start: int,
        visible_end: int,
        *, continuous=None,
    ) -> None:
        topic_for_run(run_id)
        self.run_id = run_id
        self.location = location
        self.warmup_start = int(warmup_start)
        self.visible_end = int(visible_end)
        self.last_seq = -1
        self.last_ts: int | None = None
        self.last_tick: int | None = None
        self.last_log_key: tuple[int, str] | None = None
        self.ended = False
        self.log_count = 0
        self.tick_count = 0
        self.expected = None
        if continuous is not None:
            # Compare every field with an independent read of the ordered
            # source, stronger than accepting a chunk checksum alone.
            self.expected = iter(continuous["expected"]())
            self.last_tick = continuous.get("last_tick")
            if continuous.get("last_key"):
                self.last_log_key = tuple(continuous["last_key"])

    def close(self):
        # Exceptions can retain this frame until the parent joins the thread.
        # The source's SQLite connection must close in its consumer thread.
        close = getattr(self.expected,"close",None)
        if close:
            close()

    def accept(self, payload: bytes | str) -> dict[str, Any]:
        if self.ended:
            raise ValueError("Received an envelope after end")
        try:
            value = json.loads(payload)
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError) as exc:
            raise ValueError("Invalid Kafka JSON envelope") from exc
        if not isinstance(value, dict):
            raise ValueError("Kafka envelope must be a JSON object")
        kind = value.get("kind")
        if not isinstance(kind, str):
            raise ValueError("Unexpected Kafka envelope kind or fields")
        expected_keys = BASE_KEYS | ({"event"} if kind == "log" else set())
        if kind not in {"log", "tick", "end"} or set(value) != expected_keys:
            raise ValueError("Unexpected Kafka envelope kind or fields")
        if isinstance(value["v"], bool) or value["v"] != 1 or value["run_id"] != self.run_id:
            raise ValueError("Kafka envelope version or run_id mismatch")
        if isinstance(value["seq"], bool) or not isinstance(value["seq"], int) or value["seq"] != self.last_seq + 1:
            raise ValueError("Kafka envelope sequence gap or duplicate")
        ts = value["ts"]
        if isinstance(ts, bool) or not isinstance(ts, int):
            raise ValueError("Kafka envelope timestamp must be an integer")
        if self.last_ts is not None and ts < self.last_ts:
            raise ValueError("Kafka envelope timestamps must be nondecreasing")

        if kind == "tick":
            if ts % 60:
                raise ValueError("Tick timestamp must be aligned to a minute")
            if self.last_log_key is not None and self.last_log_key[0] >= ts:
                raise ValueError("Tick must precede log events at its timestamp")
            if self.last_tick is None:
                if ts != self.warmup_start:
                    raise ValueError("Replay must start with the warm-up tick")
            elif ts != self.last_tick + 60:
                raise ValueError("Replay tick sequence has a gap or duplicate")
            if ts > self.visible_end or self.expected is not None and ts==self.visible_end:
                raise ValueError("Tick is after the visible end")
            self.last_tick = ts
            self.tick_count += 1
        elif kind == "log":
            event = value["event"]
            if not isinstance(event, dict) or set(event) != EVENT_KEYS:
                raise ValueError("Log envelope contains unexpected fields")
            if not all(isinstance(event[key], str) for key in EVENT_KEYS):
                raise ValueError("Log envelope fields must be strings")
            if self.expected is not None:
                if next(self.expected,None)!={"ts":ts,**event}:
                    raise ValueError("Continuous BGL source mismatch")
            elif event["location"] != self.location:
                raise ValueError("Log envelope is outside the selected location")
            if not self.warmup_start <= ts < self.visible_end:
                raise ValueError("Log envelope is outside the replay interval")
            if self.last_tick is None or self.last_tick < (ts // 60) * 60:
                raise ValueError("Minute tick must precede logs at that timestamp")
            key = (ts, event["event_id"])
            if self.last_log_key is not None and key <= self.last_log_key:
                raise ValueError("Log events are not ordered by timestamp and event_id")
            self.last_log_key = key
            self.log_count += 1
        else:
            final = self.visible_end if self.expected is None else (self.visible_end-1)//60*60
            if self.expected is not None and next(self.expected,None) is not None:
                raise ValueError("Incomplete continuous source")
            if ts != self.visible_end or self.last_tick != final:
                raise ValueError("End must follow the final visible-end tick")
            self.ended = True

        self.last_seq = value["seq"]
        self.last_ts = ts
        return value

    def summary(self) -> dict[str, Any]:
        return {
            "completed": self.ended,
            "log_count": self.log_count,
            "tick_count": self.tick_count,
            "last_seq": self.last_seq,
        }


def consume_run(
    bootstrap: str,
    topic: str,
    run_id: str,
    scenario: dict[str, Any],
    *,
    stop_event: threading.Event | None = None,
    on_envelope: Callable[[dict[str, Any]], None] | None = None,
    timeout: float = 30.0,
    consumer_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Consume from offset zero and validate each envelope before processing."""
    from confluent_kafka import Consumer, KafkaError, TopicPartition

    if topic != topic_for_run(run_id):
        raise ValueError("Run topic does not match run_id")
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    stop_event = stop_event or threading.Event()
    consumer_factory = consumer_factory or Consumer
    consumer = consumer_factory(
        {
            "bootstrap.servers": bootstrap,
            "group.id": f"bgl-demo-consumer-{run_id}",
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
            # The run can span minutes; individual Kafka requests should not.
            "socket.timeout.ms": min(30_000, max(1000, int(timeout * 1000))),
            "enable.partition.eof": False,
        }
    )
    validator = EnvelopeValidator(
        run_id,
        scenario["location"],
        scenario["warmup_start_epoch"],
        scenario["visible_end_epoch_exclusive"],
        continuous=scenario if scenario.get("continuous") else None,
    )
    deadline = time.monotonic() + timeout
    try:
        consumer.assign([TopicPartition(topic, 0, 0)])
        while time.monotonic() < deadline:
            message = consumer.poll(min(0.2, max(0.0, deadline - time.monotonic())))
            if message is None:
                if stop_event.is_set():
                    break
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    continue
                raise RuntimeError(f"Kafka consume failed: {message.error()}")
            envelope = validator.accept(message.value())
            if on_envelope is not None:
                on_envelope(envelope)
            if scenario.get("continuous"):
                scenario["pacer"].consumed = envelope["seq"]
                deadline = time.monotonic()+timeout
            if envelope["kind"] == "end":
                return validator.summary()
        if stop_event.is_set():
            result = validator.summary()
            result["stopped"] = True
            return result
        raise TimeoutError(f"Kafka run {run_id} ended without an end envelope")
    finally:
        try:
            validator.close()
        finally:
            consumer.close()
