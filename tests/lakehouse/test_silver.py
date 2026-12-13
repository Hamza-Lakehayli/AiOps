import json
import os
from uuid import uuid4

import pytest

from lakehouse.silver import parse_envelope


@pytest.mark.parametrize(("payload", "reason"), [
    (b"{", "invalid_json"),
    (b"[]", "invalid_kind"),
    (b'{"v":1,"run_id":"r","seq":0,"ts":60,"kind":"tick","label":1}', "invalid_fields"),
    (b'{"v":1,"run_id":"r","seq":true,"ts":60,"kind":"tick"}', "invalid_timestamp_or_sequence"),
])
def test_invalid_envelopes_are_classified(payload, reason):
    result = parse_envelope(payload, "r")
    assert len(result) == 9
    assert result[0] == reason


def test_valid_log_preserves_fields():
    raw = dict(v=1, run_id="r", seq=1, ts=61, kind="log", event=dict(
        event_id="1", location="here", level="INFO", component="worker", message=""))
    assert parse_envelope(json.dumps(raw).encode(), "r") == (
        None, 1, 61, "log", "1", "here", "INFO", "worker", "")


@pytest.mark.skipif(os.environ.get("BGL_SPARK_TESTS") != "1", reason="Requires Spark and MinIO")
def test_silver_retry_deduplication_and_quarantine():
    from lakehouse.bronze import ensure_bucket, session
    from lakehouse.silver import materialize
    from logml_demo.replay import iter_envelopes, topic_for_run

    run_id = uuid4().hex
    root = f"s3a://bgl-lakehouse/silver-verification/{run_id}"
    bronze, silver, quarantine = (f"{root}/{table}" for table in ("bronze", "silver", "quarantine"))
    scenario = dict(location="here", warmup_start_epoch=0, visible_start_epoch=60,
                    visible_end_epoch_exclusive=120)
    log = dict(event_id="id", ts=10, location="here", level="INFO", component="APP", message="test")
    ticks = list(iter_envelopes([log], scenario, run_id))
    payloads = [json.dumps(row).encode() for row in ticks]
    topic = topic_for_run(run_id)
    ensure_bucket()
    spark = session()
    try:
        def ingest(values):
            rows = [(topic, 0, index, value) for index, value in enumerate(values)]
            spark.createDataFrame(rows, "topic string, partition int, offset long, value binary").write.format(
                "delta").mode("overwrite").save(bronze)

        def read(path):
            return spark.read.format("delta").load(path)

        ingest(payloads + [payloads[1], b"{"])
        assert materialize(spark, run_id, scenario, bronze, silver, quarantine) == {
            "logs": 1, "accepted": 5, "quarantine": 1}
        assert read(silver).where("kind = 'log'").select("offset").first().offset == 1
        assert read(quarantine).select("reason").first().reason == "invalid_json"
        assert read(f"{silver}-manifest").first().complete is True

        conflicting = {**ticks[1], "event": {**ticks[1]["event"], "message": "changed"}}
        ingest(payloads + [json.dumps(conflicting).encode()])
        with pytest.raises(ValueError, match="incomplete"):
            materialize(spark, run_id, scenario, bronze, silver, quarantine)
        assert [row.reason for row in read(quarantine).collect()] == ["conflicting_sequence"] * 2
        assert read(f"{silver}-manifest").first().complete is False

        out_of_order = [json.dumps({**row, "seq": seq}).encode()
                        for seq, row in enumerate((ticks[0], ticks[2], ticks[1], *ticks[3:]))]
        for invalid in (payloads[:-1], out_of_order):
            ingest(invalid)
            with pytest.raises(ValueError, match="incomplete"):
                materialize(spark, run_id, scenario, bronze, silver, quarantine)
            assert read(f"{silver}-manifest").first().complete is False
    finally:
        spark.stop()
