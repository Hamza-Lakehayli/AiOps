"""Measure and reconcile a prepublished load run on Kafka/Delta/MinIO."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from .bronze import ensure_bucket, ingest, session, storage_client
from .silver import materialize


def main():
    from pyspark.sql import functions as F

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="Directory with scenario and publication JSON.")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    published = json.loads((args.input / "publication.json").read_text(encoding="utf-8"))
    scenario = json.loads((args.input / "scenario.json").read_text(encoding="utf-8"))
    run_id = published["run_id"]
    bucket = "bgl-lakehouse"
    prefix = f"load/{run_id}"
    root = f"s3a://{bucket}/{prefix}"
    checkpoint = f"/checkpoints/load-{run_id}"
    if Path(checkpoint, "bgl-binding.json").exists():
        parser.error("Load timing requires a fresh publication and checkpoint.")
    ensure_bucket(bucket)
    spark = session()
    try:
        started = perf_counter()
        job = ingest(spark, topic=published["topic"], output=f"{root}/bronze",
                     checkpoint=checkpoint, available_now=True, max_offsets=25_000)
        job.awaitTermination()
        bronze_seconds = perf_counter() - started
        rows = spark.read.format("delta").load(f"{root}/bronze")
        stats = rows.agg(F.count("*").alias("total"), F.countDistinct("topic", "partition", "offset").alias("keys"),
                         F.max("offset").alias("last_offset"),
                         F.sum(F.length("value")).alias("payload_bytes"),
                         F.expr("percentile_approx((unix_millis(ingested_at) - unix_millis(broker_timestamp)) "
                                "/ 1000.0, array(0.5, 0.95))").alias("arrival_to_ingestion_seconds")).first()
        if stats.total != published["acked_messages"] or stats.keys != stats.total:
            raise ValueError(f"Bronze reconciliation failed: {stats}")
        started = perf_counter()
        silver = materialize(spark, run_id, scenario, f"{root}/bronze", f"{root}/silver", f"{root}/quarantine")
        silver_seconds = perf_counter() - started
        if silver["logs"] != scenario["logs_total"] or silver["quarantine"]:
            raise ValueError(f"Silver reconciliation failed: {silver}")
        pages = storage_client().get_paginator("list_objects_v2")
        object_bytes = {
            table: sum(obj["Size"] for page in pages.paginate(Bucket=bucket, Prefix=f"{prefix}/{table}/")
                       for obj in page.get("Contents", ()))
            for table in ("bronze", "silver", "quarantine")
        }
        peak_file = Path("/sys/fs/cgroup/memory.peak")
        report = dict(run_id=run_id, spark=spark.version, hadoop=spark._jvm.org.apache.hadoop.util.VersionInfo.getVersion(),
                      partitions=1, offset_batch_limit=25_000, driver_memory="2g", worker_threads=2,
                      published_seconds=published["published_seconds"], bronze_seconds=bronze_seconds,
                      silver_seconds=silver_seconds, bronze_logs_per_second=silver["logs"] / bronze_seconds,
                      end_offset_lag=published["acked_messages"] - (stats.last_offset + 1),
                      arrival_to_ingestion_p50_p95_seconds=[float(value) for value in stats.arrival_to_ingestion_seconds],
                      bronze_payload_bytes=stats.payload_bytes,
                      minio_object_bytes=object_bytes,
                      spark_container_peak_bytes=int(peak_file.read_text()) if peak_file.is_file() else None,
                      bronze=stats.total, silver=silver)
        args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
