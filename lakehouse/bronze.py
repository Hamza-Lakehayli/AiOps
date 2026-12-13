"""Checkpointed Kafka ingestion with unmodified Kafka values."""

import argparse
import json
import os
from pathlib import Path

PACKAGES = ",".join((
    "org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.6",
    "io.delta:delta-spark_2.12:3.3.2",
    "org.apache.hadoop:hadoop-aws:3.3.4",
))


def session():
    from pyspark.sql import SparkSession

    ivy = Path("/tmp/bgl-ivy.xml")
    ivy.write_text(
        '<ivysettings><settings defaultResolver="central"/><resolvers>'
        '<ibiblio name="central" m2compatible="true" root="https://repo.maven.apache.org/maven2"/>'
        '</resolvers></ivysettings>', encoding="utf-8"
    )
    builder = (SparkSession.builder.appName("bgl-lakehouse").master("local[2]")
               .config("spark.jars.packages", PACKAGES).config("spark.jars.ivySettings", str(ivy))
               .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
               .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
               .config("spark.sql.shuffle.partitions", "2").config("spark.ui.enabled", "false")
               .config("spark.sql.session.timeZone", "UTC"))
    if os.getenv("MINIO_ROOT_USER"):
        builder = (builder.config("spark.hadoop.fs.s3a.endpoint", "http://minio:9000")
                   .config("spark.hadoop.fs.s3a.path.style.access", "true")
                   .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
                   .config("spark.hadoop.fs.s3a.aws.credentials.provider",
                           "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider")
                   .config("spark.hadoop.fs.s3a.access.key", os.environ["MINIO_ROOT_USER"])
                   .config("spark.hadoop.fs.s3a.secret.key", os.environ["MINIO_ROOT_PASSWORD"]))
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


def storage_client():
    import boto3
    from botocore.config import Config

    return boto3.client("s3", endpoint_url="http://minio:9000", region_name="us-east-1",
                        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
                        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
                        config=Config(s3={"addressing_style": "path"}))


def ensure_bucket(bucket="bgl-lakehouse"):
    from botocore.exceptions import ClientError

    client = storage_client()
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        client.create_bucket(Bucket=bucket)


def bind_checkpoint(checkpoint, *, topic, output, bootstrap):
    root = Path(checkpoint)
    root.mkdir(parents=True, exist_ok=True)
    binding = root / "bgl-binding.json"
    expected = dict(topic=topic, output=output, bootstrap=bootstrap)
    if binding.exists():
        if json.loads(binding.read_text(encoding="utf-8")) != expected:
            raise ValueError("Checkpoint is already bound to another Kafka input or Delta output")
    else:
        if any(root.iterdir()):
            raise ValueError("Cannot adopt an existing unbound checkpoint")
        with binding.open("x", encoding="utf-8") as stream:
            json.dump(expected, stream)


def ingest(spark, *, topic, output, checkpoint, bootstrap="kafka:29094",
           available_now=False, max_offsets=None):
    from pyspark.sql import functions as F

    bind_checkpoint(checkpoint, topic=topic, output=output, bootstrap=bootstrap)
    reader = (spark.readStream.format("kafka").option("kafka.bootstrap.servers", bootstrap)
              .option("subscribe", topic).option("startingOffsets", "earliest")
              .option("failOnDataLoss", "true"))
    if max_offsets is not None:
        if max_offsets <= 0:
            raise ValueError("max offsets must be positive")
        reader = reader.option("maxOffsetsPerTrigger", max_offsets)
    bronze = reader.load().select("topic", "partition", "offset", "key", "value",
                                  F.col("timestamp").alias("broker_timestamp"),
                                  F.current_timestamp().alias("ingested_at"))
    writer = bronze.writeStream.format("delta").outputMode("append").option("checkpointLocation", checkpoint)
    if available_now:
        writer = writer.trigger(availableNow=True)
    return writer.start(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--bootstrap", default="kafka:29094")
    parser.add_argument("--available-now", action="store_true")
    parser.add_argument("--max-offsets-per-trigger", type=int)
    args = parser.parse_args()
    if args.output.startswith("s3a://"):
        ensure_bucket(args.output.split("/")[2])
    spark = session()
    try:
        query = ingest(spark, topic=args.topic, output=args.output, checkpoint=args.checkpoint,
                       bootstrap=args.bootstrap, available_now=args.available_now,
                       max_offsets=args.max_offsets_per_trigger)
        query.awaitTermination()
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
