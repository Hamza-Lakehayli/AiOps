"""Build causal Gold features in Spark and export verified Silver for replay."""

import argparse
import hashlib
import json
from pathlib import Path

from logml.windows import LEVELS

from .bronze import session


def windows(events, scenario):
    from pyspark.sql import functions as F

    first = scenario["visible_start_epoch"]
    end = scenario["visible_end_epoch_exclusive"]
    ticks = events.where((F.col("kind") == "tick") & (F.col("ts") >= first)).select(
        F.col("ts").alias("tick"))
    logs = (events.where("kind = 'log'")
            .withColumn("first_tick", F.greatest(F.lit(first), F.expr("(ts DIV 60 + 1) * 60")))
            .withColumn("last_tick", F.least(F.lit(end), F.expr("((ts + 1800) DIV 60) * 60")))
            .where("first_tick <= last_tick").withColumn(
                "tick", F.explode(F.sequence("first_tick", "last_tick", F.lit(60)))))
    recent = F.col("ts") >= F.col("tick") - 300
    count = F.count("*")
    features = logs.groupBy("tick").agg(
        count.alias("n_logs"),
        *(F.count(F.when(F.col("level") == level, 1)).alias(f"n_{level.lower()}") for level in LEVELS),
        F.countDistinct("component").alias("n_components"),
        (F.count(F.when(F.col("message") == "", 1)) / count).alias("message_missing_fraction"),
        (F.col("tick") - F.max("ts")).alias("seconds_since_last_log"),
        F.count(F.when(recent, 1)).alias("n_logs_5m"),
        *(F.count(F.when(recent & (F.col("level") == level), 1)).alias(f"n_{level.lower()}_5m") for level in LEVELS),
    )
    return ticks.join(features, "tick", "left").withColumn("empty", F.col("n_logs").isNull())


def export_run(spark, run_id, scenario, silver, gold, export):
    from pyspark.sql import functions as F

    if not spark.read.format("delta").load(silver.rstrip("/") + "-manifest").where(
        F.col("complete") & (F.col("run_id") == run_id)).count():
        raise ValueError("Silver run was not committed")
    events = spark.read.format("delta").load(silver)
    features = windows(events, scenario)
    features.write.format("delta").mode("overwrite").save(gold + "/windows")
    export.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with (export / "envelopes.jsonl.tmp").open("wb") as stream:
        for row in events.orderBy("seq").select("value").toLocalIterator():
            line = json.dumps(json.loads(bytes(row.value)), ensure_ascii=False).encode("utf-8") + b"\n"
            stream.write(line)
            digest.update(line)
    with (export / "windows.jsonl.tmp").open("w", encoding="utf-8") as stream:
        for row in features.orderBy("tick").toLocalIterator():
            stream.write(json.dumps(row.asDict(), allow_nan=False) + "\n")
    manifest = dict(version=1, run_id=run_id, source="delta-silver",
                    sha256=digest.hexdigest(), scenario=scenario)
    manifest_json = json.dumps(manifest, allow_nan=False)
    counts = events.groupBy("run_id", "kind").count()
    counts.withColumn("manifest_json", F.lit(manifest_json)).write.format("delta").mode("overwrite").save(gold + "/run")
    (export / "envelopes.jsonl.tmp").replace(export / "envelopes.jsonl")
    (export / "windows.jsonl.tmp").replace(export / "windows.jsonl")
    (export / "manifest.json.tmp").write_text(manifest_json, encoding="utf-8")
    (export / "manifest.json.tmp").replace(export / "manifest.json")


def main():
    from logml_demo.replay import topic_for_run

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build")
    for name in ("run-id", "silver", "gold", "scenario", "export"):
        build.add_argument(f"--{name}", required=True)
    scores = sub.add_parser("scores")
    scores.add_argument("--input", required=True)
    scores.add_argument("--gold", required=True)
    args = parser.parse_args()
    spark = session()
    try:
        if args.command == "build":
            topic_for_run(args.run_id)
            scenario = json.loads(Path(args.scenario).read_text(encoding="utf-8"))
            export_run(spark, args.run_id, scenario, args.silver, args.gold, Path(args.export))
        else:
            spark.read.json(args.input).write.format("delta").mode("overwrite").save(args.gold + "/scores")
            print(f"Gold scores read back: {spark.read.format('delta').load(args.gold + '/scores').count()}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
