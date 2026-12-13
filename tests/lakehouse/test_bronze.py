import os
import subprocess
from uuid import uuid4

import pytest

from lakehouse.bronze import bind_checkpoint


def test_checkpoint_binding(tmp_path):
    root = tmp_path / "checkpoint"
    bind_checkpoint(root, topic="one", output="delta", bootstrap="kafka")
    bind_checkpoint(root, topic="one", output="delta", bootstrap="kafka")
    with pytest.raises(ValueError, match="already bound"):
        bind_checkpoint(root, topic="two", output="delta", bootstrap="kafka")


@pytest.mark.skipif(os.environ.get("BGL_REAL_LAKEHOUSE") != "1", reason="Requires Kafka and MinIO")
def test_restart_reconciles_kafka_keys_and_values():
    from confluent_kafka import Producer
    from logml_demo.replay import create_run_topic

    run_id = uuid4().hex
    topic = create_run_topic("127.0.0.1:29092", run_id)
    path = f"s3a://bgl-lakehouse/recovery/{run_id}"
    spark = ["docker", "compose", "-p", "bgl-demo", "-f", "infra/compose.kafka-demo.yml",
             "-f", "infra/compose.lakehouse.yml", "run", "--rm", "-T", "spark"]
    bronze = spark + ["-m", "lakehouse.bronze", "--topic", topic, "--output", path,
                      "--checkpoint", f"/checkpoints/recovery-{run_id}", "--available-now",
                      "--max-offsets-per-trigger", "2"]
    producer = Producer({"bootstrap.servers": "127.0.0.1:29092"})

    def append(value):
        def delivered(err, _):
            assert err is None, err

        producer.produce(topic, value=value, key=b"verify", callback=delivered)
        assert producer.flush(10) == 0

    def verify(expected):
        check = f"""
from lakehouse.bronze import session
s = session()
rows = s.read.format("delta").load({path!r}).orderBy("offset").collect()
assert [(r.topic, r.partition, r.offset, bytes(r.key), bytes(r.value)) for r in rows] == [
    ({topic!r}, 0, i, b"verify", value) for i, value in enumerate({expected!r})]
s.stop()
"""
        subprocess.run(spark + ["-c", check], check=True, timeout=180)

    append(b"before")
    subprocess.run(bronze, check=True, timeout=180)
    verify([b"before"])
    append(b"\x00\xffafter")
    subprocess.run(bronze, check=True, timeout=180)
    verify([b"before", b"\x00\xffafter"])
