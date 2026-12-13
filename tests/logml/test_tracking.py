import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from logml.tracking import publish


def test_publish_distinguishes_changed_reports_and_reuses_finished_imports():
    client = Mock()
    client.get_experiment_by_name.return_value = SimpleNamespace(experiment_id="1")
    finished = {}
    imported = {}
    summaries = {}

    def search_runs(_experiment, query, **_):
        key = query.split("'")[1]
        return [finished[key]] if key in finished else []

    def create_run(_experiment, *, tags, run_name):
        run_id = str(len(imported))
        run = SimpleNamespace(info=SimpleNamespace(run_id=run_id))
        imported[run_id] = (tags["import_key"], run)
        return run

    def finish(run_id, *, status):
        if status == "FINISHED":
            key, run = imported[run_id]
            finished[key] = run

    def log_artifact(run_id, path):
        assert Path(path).name == "benchmark-summary.json"
        summaries[run_id] = json.loads(Path(path).read_text(encoding="utf-8"))

    client.search_runs.side_effect = search_runs
    client.create_run.side_effect = create_run
    client.set_terminated.side_effect = finish
    client.log_artifact.side_effect = log_artifact
    report = dict(experiment="bgl-v1", name="rule", params={}, metrics={},
                  tags={"source_sha256": "original"}, artifact={"episodes": 1})
    assert publish(client, report) == publish(client, report) == "0"
    updated = {**report, "tags": {"source_sha256": "updated"}, "artifact": {"episodes": 2}}
    assert publish(client, updated) == publish(client, updated) == "1"
    assert summaries == {"0": {"episodes": 1}, "1": {"episodes": 2}}


def test_partial_upload_is_marked_failed():
    client = Mock()
    client.search_runs.return_value = []
    client.create_run.return_value.info.run_id = "partial"
    client.log_artifact.side_effect = ConnectionError("Tracker unavailable")
    report = dict(experiment="bgl-v1", name="rule", params={}, metrics={}, tags={}, artifact={})
    with pytest.raises(ConnectionError, match="Tracker unavailable"):
        publish(client, report)
    client.set_terminated.assert_called_once_with("partial", status="FAILED")
