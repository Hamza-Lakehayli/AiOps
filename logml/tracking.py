"""Publish aggregate reports to a local MLflow server, independently of replay."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from .tracking_records import records


def publish(client, record):
    encoded = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
    key = hashlib.sha256(encoded.encode()).hexdigest()
    experiment = client.get_experiment_by_name(record["experiment"])
    experiment_id = experiment.experiment_id if experiment else client.create_experiment(record["experiment"])
    existing = client.search_runs(
        [experiment_id], f"tags.import_key = '{key}' AND attributes.status = 'FINISHED'", max_results=1)
    if existing:
        return existing[0].info.run_id
    run = client.create_run(experiment_id, tags={**record["tags"], "import_key": key}, run_name=record["name"])
    run_id = run.info.run_id
    try:
        for name, value in record["params"].items():
            if value is not None:
                client.log_param(run_id, name, value)
        for name, value in record["metrics"].items():
            client.log_metric(run_id, name, value)
        with TemporaryDirectory(prefix="bgl-mlflow-") as directory:
            path = Path(directory) / "benchmark-summary.json"
            path.write_text(json.dumps(record["artifact"], indent=2, allow_nan=False), encoding="utf-8")
            client.log_artifact(run_id, str(path))
        client.set_terminated(run_id, status="FINISHED")
    except Exception:
        try:
            client.set_terminated(run_id, status="FAILED")
        except Exception:
            pass
        raise
    return run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("publish",))
    parser.add_argument("--tracking-uri", default="http://127.0.0.1:5000")
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts/logml"))
    args = parser.parse_args()
    uri = urlsplit(args.tracking_uri)
    if uri.scheme != "http" or uri.hostname not in ("127.0.0.1", "localhost") or uri.username:
        parser.error("This exporter only supports a local HTTP tracking server")
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_TIMEOUT", "10")
    os.environ.setdefault("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    try:
        from mlflow import MlflowClient

        prepared = list(records(args.artifacts))
        client = MlflowClient(tracking_uri=args.tracking_uri)
        outputs = {(record["experiment"] + "/" + record["name"]): publish(client, record) for record in prepared}
        print(json.dumps(outputs, sort_keys=True))
    except Exception as exc:
        parser.exit(1, f"MLflow publication failed: {exc}\n")


if __name__ == "__main__":
    main()
