"""Deliver accepted events and project only original, byte-matched intake records."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import uuid

from confluent_kafka import Consumer, KafkaException, Producer
from confluent_kafka.admin import AdminClient, NewTopic

from . import store
from .contracts import Batch
from .identity import Principal
from .profile import load_profile

CLUSTER = "XfJtEfhnTleB023QkluPeQ"
TOPIC = "ops7.telemetry.v1"
GROUP = "ops7.project.v1"


def clients(bootstrap, topic, group):
    config = {"bootstrap.servers": bootstrap, "socket.timeout.ms": 5000}
    admin = AdminClient(config)
    meta = admin.list_topics(timeout=8)
    if meta.cluster_id != CLUSTER:
        raise ValueError("Wrong Kafka cluster; refusing to write")
    if topic not in meta.topics:
        request = NewTopic(topic, num_partitions=3, replication_factor=1,
                           config={"retention.ms":"86400000", "segment.ms":"3600000"})
        admin.create_topics([request], request_timeout=10)[topic].result(timeout=12)
    parts = admin.list_topics(topic, timeout=8).topics[topic].partitions
    if set(parts) != {0,1,2}:
        raise ValueError("Unexpected partition layout")
    producer = Producer({**config, "enable.idempotence":True, "acks":"all", "message.timeout.ms":10000})
    consumer = Consumer({**config, "group.id":group, "enable.auto.commit":False,
                         "enable.auto.offset.store":False, "auto.offset.reset":"earliest"})
    consumer.subscribe([topic])
    return producer, consumer


def envelope(row):
    return store.encode(dict(schema=1, seq=row["seq"], scope=row["scope"], source=row["source"],
                             received=row["received"], event=json.loads(row["payload"])))


def relay(path, producer, topic=TOPIC, *, partition=None):
    with store.connect(path) as db:
        rows = db.execute("SELECT * FROM outbox WHERE delivered IS NULL ORDER BY seq LIMIT 500").fetchall()
    if not rows:
        return 0
    delivered = []

    def callback(seq):
        def acknowledge(error, message):
            if error is None:
                delivered.append((time.time(), seq))
        return acknowledge

    for row in rows:
        producer.produce(topic, key=f"{row['scope']}/{row['service']}", value=envelope(row),
                         partition=-1 if partition is None else partition, on_delivery=callback(row["seq"]))
    outstanding = producer.flush(12)
    with store.connect(path, write=True) as db:
        db.executemany("UPDATE outbox SET delivered=? WHERE seq=?", delivered)
    if outstanding or len(delivered) != len(rows):
        raise RuntimeError("Broker delivery incomplete")
    return len(delivered)


def project(path, messages):
    """SQLite commit first. Replaying a committed offset cannot duplicate an event."""
    with store.connect(path, write=True) as db:
        for message in messages:
            if message.error():
                raise KafkaException(message.error())
            partition, offset = message.partition(), message.offset()
            previous = db.execute("SELECT next_offset FROM progress WHERE partition_id=?", (partition,)).fetchone()
            if previous and offset < previous[0]:
                continue
            raw = message.value() or b""
            now = time.time()
            try:
                seq = json.loads(raw)["seq"]
                if type(seq) is not int or not 0 < seq < 2**63:
                    raise ValueError("Invalid event sequence")
                row = db.execute("SELECT * FROM outbox WHERE seq=?", (seq,)).fetchone()
                if not row or envelope(row) != raw:
                    raise ValueError("Event does not match intake")
                at = datetime.fromisoformat(json.loads(row["payload"])["at"]).timestamp()
                db.execute("INSERT OR IGNORE INTO projection VALUES(?,?,?)",
                           (seq, now, int(row["received"]-at>30 or now-at>30)))
            except (KeyError, TypeError, ValueError, RecursionError):
                store.quarantine(db, raw, "unrecognized stream record", now)
            db.execute("INSERT OR REPLACE INTO progress VALUES(?,?)", (partition, offset+1))


def consume(path, consumer):
    messages = consumer.consume(500, timeout=.15)
    if messages:
        project(path, messages)
        last = {m.partition():m for m in messages}
        for message in last.values():
            offsets = consumer.commit(message=message, asynchronous=False)
            if any(item.error for item in offsets):
                raise RuntimeError("Consumer checkpoint failed")
    return len(messages)


def run(profile, stop):
    path = profile.home/"platform.sqlite"
    store.initialize(path)
    # Fresh evidence runs never share offsets or pending traffic with an earlier profile.
    suffix = "" if profile.home.name=="state" else "."+profile.registry()["credentials"]["source-orders"][:16]
    topic, group = TOPIC+suffix, GROUP+suffix
    while not stop.is_set():
        consumer = None
        try:
            producer, consumer = clients(profile.bootstrap, topic, group)
            updated = 0
            while not stop.is_set():
                relay(path, producer,topic)
                consume(path, consumer)
                if time.monotonic()-updated >= 1:
                    with store.connect(path, write=True) as db:
                        db.execute("INSERT OR REPLACE INTO components VALUES('stream',?,'ready')", (time.time(),))
                    updated = time.monotonic()
        except (KafkaException, TimeoutError, RuntimeError, sqlite3.OperationalError) as error:
            print(f"Stream retry: {type(error).__name__}", flush=True)
            stop.wait(2)
        finally:
            if consumer:
                consumer.close()


def verify(profile):
    topic = f"ops7.verify.{uuid.uuid4().hex}"
    producer, consumer = clients(profile.bootstrap, topic, topic)
    actor = Principal("source-orders", "producer", frozenset(["orders"]))
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"verify.sqlite"
            store.initialize(path)
            for partition in range(3):
                batch = Batch.model_validate({"schema":1, "events":[{
                    "id":str(uuid.uuid4()), "service":"orders", "instance":"orders-a", "operation":"submit",
                    "kind":"log", "at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
                    "data":{"level":"info", "code":"started"}}]})
                store.accept_batch(path, actor, batch, time.time())
                relay(path, producer, topic, partition=partition)
                # Simulate lost acknowledgement: send the same accepted ID again.
                with store.connect(path, write=True) as db:
                    db.execute("UPDATE outbox SET delivered=NULL WHERE seq=?", (partition+1,))
                relay(path, producer, topic, partition=partition)
            deadline = time.monotonic()+25
            while time.monotonic() < deadline:
                messages = consumer.consume(6, timeout=.5)
                if not messages:
                    continue
                project(path, messages)
                project(path, messages)
                for msg in messages:
                    consumer.commit(message=msg, asynchronous=False)
                with store.connect(path) as db:
                    offsets = dict(db.execute("SELECT partition_id,next_offset FROM progress"))
                    if offsets == {0:2,1:2,2:2} and db.execute("SELECT COUNT(*) FROM projection").fetchone()[0] == 3:
                        return {"cluster":CLUSTER, "partitions":3, "delivered":6, "unique":3}
            raise TimeoutError("Unreconciled three-partition delivery")
    finally:
        consumer.close()


if __name__ == "__main__":
    from threading import Event
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run","verify"))
    args = parser.parse_args()
    if args.command == "verify":
        print(json.dumps(verify(load_profile())))
    else:
        run(load_profile(), Event())
