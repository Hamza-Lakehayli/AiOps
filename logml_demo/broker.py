"""Isolated Kafka broker readiness and nonce round-trip probe."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from typing import Any


DEFAULT_BOOTSTRAP = os.environ.get("DEMO_KAFKA_BOOTSTRAP", "127.0.0.1:29092")


def wait_for_topic(admin, topic, timeout):
    """Wait for the broker to advertise the one replica acknowledged by the controller."""
    deadline = time.monotonic() + timeout
    while (remaining := deadline - time.monotonic()) > 0:
        metadata = admin.list_topics(topic=topic, timeout=remaining).topics.get(topic)
        if metadata is not None and metadata.error is None and metadata.partitions:
            if set(metadata.partitions) != {0}:
                raise RuntimeError(f"Kafka topic {topic} must have exactly one partition")
            partition = metadata.partitions[0]
            if len(partition.replicas) > 1:
                raise RuntimeError(f"Kafka topic {topic} must have exactly one replica")
            if len(partition.replicas) == len(partition.isrs) == 1:
                return partition
        time.sleep(min(0.1, max(0, deadline - time.monotonic())))
    raise RuntimeError(f"Kafka topic metadata unavailable or replica not ready for {topic}")


def probe(bootstrap: str = DEFAULT_BOOTSTRAP, timeout: float = 15.0) -> dict[str, Any]:
    """Verify broker metadata and a uniquely named topic's produce/consume path.

    The topic is intentionally retained: on a shared broker this probe never
    deletes data or changes an existing topic.
    """
    from confluent_kafka import Consumer, KafkaError, Producer, TopicPartition
    from confluent_kafka.admin import AdminClient, NewTopic

    if timeout <= 0:
        raise ValueError("timeout must be positive")

    suffix = uuid.uuid4().hex
    topic = f"bgl-demo-probe-{suffix}"
    nonce = uuid.uuid4().hex
    deadline = time.monotonic() + timeout

    def remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError(f"Kafka probe timed out after {timeout:.1f}s")
        return left

    common = {
        "bootstrap.servers": bootstrap,
        "socket.timeout.ms": max(1000, int(timeout * 1000)),
        "request.timeout.ms": max(1000, int(timeout * 1000)),
    }
    admin = AdminClient(common)
    metadata = admin.list_topics(timeout=remaining())
    if not metadata.brokers:
        raise RuntimeError(f"No Kafka brokers advertised by {bootstrap}")
    if not metadata.cluster_id:
        raise RuntimeError(f"Kafka cluster metadata is incomplete for {bootstrap}")

    futures = admin.create_topics(
        [
            NewTopic(
                topic,
                num_partitions=1,
                replication_factor=1,
                config={"retention.ms": "3600000", "segment.ms": "300000"},
            )
        ],
        request_timeout=max(1, int(remaining())),
    )
    futures[topic].result(timeout=remaining())

    partition = wait_for_topic(admin, topic, remaining())

    payload = json.dumps(
        {"purpose": "readiness-probe", "nonce": nonce},
        separators=(",", ":"),
    ).encode("utf-8")
    delivery: list[tuple[Any, Any]] = []
    producer = Producer({**common, "enable.idempotence": True, "acks": "all"})

    def on_delivery(error: Any, message: Any) -> None:
        delivery.append((error, message))

    producer.produce(topic, key=nonce.encode("ascii"), value=payload, callback=on_delivery)
    while not delivery:
        producer.poll(min(0.2, remaining()))
    error, delivered = delivery[0]
    if error is not None:
        raise RuntimeError(f"Kafka probe message delivery failed: {error}")
    if delivered.topic() != topic or delivered.partition() != 0:
        raise RuntimeError("Kafka probe was delivered to an unexpected topic or partition")
    left = producer.flush(remaining())
    if left:
        raise TimeoutError(f"Kafka producer still has {left} message(s) queued")

    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap,
            "socket.timeout.ms": max(1000, int(timeout * 1000)),
            "group.id": f"bgl-demo-probe-{suffix}",
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
            "isolation.level": "read_committed",
        }
    )
    try:
        consumer.assign([TopicPartition(topic, 0, 0)])
        while True:
            message = consumer.poll(min(0.2, remaining()))
            if message is None:
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    continue
                raise RuntimeError(f"Kafka probe consume failed: {message.error()}")
            try:
                received = json.loads(message.value().decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RuntimeError("Kafka probe received an invalid payload") from exc
            if (
                message.key() != nonce.encode("ascii")
                or received != {"purpose": "readiness-probe", "nonce": nonce}
            ):
                raise RuntimeError("Kafka probe nonce did not round-trip unchanged")
            return {
                "status": "KAFKA_ROUNDTRIP_OK",
                "bootstrap": bootstrap,
                "cluster_id": metadata.cluster_id,
                "brokers": sorted(metadata.brokers),
                "topic": topic,
                "partitions": 1,
                "replicas": len(partition.replicas),
                "roundtrip": "matched",
            }
    finally:
        consumer.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("probe", help="verify metadata and a Kafka message round trip")
    command.add_argument("--bootstrap", default=DEFAULT_BOOTSTRAP)
    command.add_argument("--timeout", type=float, default=15.0)
    args = parser.parse_args(argv)
    try:
        result = probe(args.bootstrap, args.timeout)
    except Exception as exc:
        print(f"KAFKA_PROBE_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
