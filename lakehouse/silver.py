"""Materialize one completed run from Bronze; keep rejected raw values."""

import argparse
import json
from pathlib import Path

from logml_demo.replay import BASE_KEYS, EVENT_KEYS, topic_for_run

from .bronze import session


def parse_envelope(raw, run_id):
    try:
        row = json.loads(bytes(raw))
    except (TypeError, ValueError):
        return ("invalid_json",) + (None,) * 8
    if not isinstance(row, dict) or row.get("kind") not in ("log", "tick", "end"):
        return ("invalid_kind",) + (None,) * 8
    kind = row["kind"]
    expected = BASE_KEYS | ({"event"} if kind == "log" else set())
    if row.keys() != expected:
        return ("invalid_fields",) + (None,) * 8
    if type(row["v"]) is not int or row["v"] != 1 or row["run_id"] != run_id:
        return ("invalid_version_or_run",) + (None,) * 8
    if any(type(row[key]) is not int or not 0 <= row[key] < 2**63 for key in ("seq", "ts")):
        return ("invalid_timestamp_or_sequence",) + (None,) * 8
    event = row.get("event", {})
    if kind == "log" and (not isinstance(event, dict) or event.keys() != EVENT_KEYS
                           or any(type(value) is not str for value in event.values())):
        return ("invalid_event",) + (None,) * 8
    return (None, row["seq"], row["ts"], kind, *(event.get(k) for k in
            ("event_id", "location", "level", "component")), event.get("message"))


def materialize(spark, run_id, scenario, bronze, silver, quarantine):
    from pyspark.sql import Window, functions as F

    topic = topic_for_run(run_id)
    if len({path.rstrip("/") for path in (bronze, silver, quarantine)}) != 3:
        raise ValueError("Bronze, Silver and quarantine paths must be distinct")
    marker = silver.rstrip("/") + "-manifest"
    spark.createDataFrame([(run_id, False)], "run_id string, complete boolean").write.format("delta").mode(
        "overwrite").save(marker)
    decode = F.udf(lambda raw: parse_envelope(raw, run_id), "reason string, seq long, ts long, kind string, "
                   "event_id string, location string, level string, component string, message string")
    incoming = (spark.read.format("delta").load(bronze).where(F.col("topic") == topic)
                .withColumn("decoded", decode("value")).select("*", "decoded.*").drop("decoded")
                .dropDuplicates(["topic", "partition", "offset"]).cache())
    good = incoming.where("reason IS NULL")
    variants = good.groupBy("seq").agg(F.countDistinct("value").alias("versions"))
    ranked = good.join(variants, "seq").withColumn(
        "rank", F.row_number().over(Window.partitionBy("seq").orderBy("partition", "offset")))
    rejected = incoming.where("reason IS NOT NULL").unionByName(
        ranked.where("versions > 1").drop("versions", "rank").withColumn("reason", F.lit("conflicting_sequence")))
    rejected.write.format("delta").mode("overwrite").save(quarantine)
    accepted = ranked.where("versions = 1 AND rank = 1").drop("versions", "rank", "reason").cache()
    order = Window.orderBy("seq")
    ordered = (accepted.withColumn("prev_ts", F.lag("ts").over(order))
               .withColumn("prev_kind", F.lag("kind").over(order)))
    start = scenario["warmup_start_epoch"]
    end = scenario["visible_end_epoch_exclusive"]
    ticks = accepted.where("kind = 'tick'")
    log_order = (accepted.where("kind = 'log'").withColumn("prev_log_ts", F.lag("ts").over(order))
                 .withColumn("prev_id", F.lag("event_id").over(order)))
    stats = accepted.agg(F.count("*"), F.min("seq"), F.max("seq")).first()
    invalid_order = ordered.where(
        (F.col("ts") < F.col("prev_ts")) |
        ((F.col("kind") == "tick") & (F.col("prev_kind") == "log") & (F.col("ts") == F.col("prev_ts"))))
    invalid_logs = log_order.where(
        (F.col("location") != scenario["location"]) | (F.col("ts") < start) | (F.col("ts") >= end) |
        ((F.col("ts") == F.col("prev_log_ts")) & (F.col("event_id") <= F.col("prev_id"))))
    invalid_ticks = ticks.where((F.col("ts") < start) | (F.col("ts") > end) | (F.col("ts") % 60 != 0))
    invalid_control = (
        stats[1] != 0 or stats[2] != stats[0] - 1 or
        accepted.where((F.col("seq") == 0) & (F.col("kind") == "tick") & (F.col("ts") == start)).count() != 1 or
        accepted.where("kind = 'end'").count() != 1 or
        ordered.where((F.col("kind") == "end") & (F.col("seq") == stats[2]) &
                      (F.col("ts") == end) & (F.col("prev_ts") == end) & (F.col("prev_kind") == "tick")).count() != 1 or
        ticks.select("ts").distinct().count() != ticks.count() or ticks.count() != (end - start) // 60 + 1)
    if invalid_control or invalid_order.limit(1).count() or invalid_logs.limit(1).count() or invalid_ticks.limit(1).count():
        raise ValueError("Silver run is incomplete or violates log/tick ordering; inspect quarantine and offsets")
    accepted.withColumn("run_id", F.lit(run_id)).write.format("delta").mode("overwrite").save(silver)
    spark.createDataFrame([(run_id, True)], "run_id string, complete boolean").write.format("delta").mode(
        "overwrite").save(marker)
    return dict(logs=accepted.where("kind = 'log'").count(), accepted=stats[0], quarantine=rejected.count())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("run-id", "bronze", "silver", "quarantine", "scenario"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    spark = session()
    try:
        scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
        print(json.dumps(materialize(spark, args.run_id, scenario, args.bronze, args.silver, args.quarantine)))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
