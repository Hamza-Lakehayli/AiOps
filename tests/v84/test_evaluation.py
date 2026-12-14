import json
import subprocess
import sys
from time import time

from lab84 import evaluate


def test_empty_workspace_trials():
    report = evaluate.evaluate()
    assert report["trials"] == 120 and report["prior_events"] == 0 and not report["training"]
    assert report["references_checked"] > 0 and not report["authority"]
    for group in ("pressure", "dependency", "backlog"):
        score = report["scores"][group]
        assert score["first_location"] == score["expected_finding"] == 20
    for group in ("healthy", "insufficient", "conflict"):
        score = report["scores"][group]
        assert score["no_diagnosis"] == score["control_status"] == 20 and not score["unsupported_alerts"]


def test_real_pipe_no_history_or_third_party_packages(tmp_path):
    command = [sys.executable, "-S", "-m"]
    contract = tmp_path/"policy.json"
    subprocess.run([*command, "ops84", "onboard", str(evaluate.DOCS/"dispatch.md"),
                    "--namespace", evaluate.NAMESPACE, "--out", str(contract)], check=True, capture_output=True)
    with subprocess.Popen([*command,"lab84.demo","--emit"], stdout=subprocess.PIPE) as producer:
        result = subprocess.run([*command,"ops84","watch",str(contract)], stdin=producer.stdout,
                                capture_output=True, check=True, timeout=20)
    first, second = [json.loads(line) for line in result.stdout.splitlines()]
    assert first["possible_mechanism"] == "pool_pressure"
    assert second["declared_path"] == ["portal","routing"]
    assert list(tmp_path.iterdir()) == [contract]


def test_unfamiliar_names_logs_only_and_no_network(tmp_path, monkeypatch):
    import socket
    def reject(*args, **kwargs):
        raise AssertionError("Unexpected external connection")
    monkeypatch.setattr(socket, "socket", reject)
    path = tmp_path/"notes.md"
    path.write_text("# Service sorter v17\nError SPOOL_FULL: Capacity reached\n"
                    "Check: Inspect available space.\n")
    engine = evaluate.Monitor(evaluate.compile_policy([path], "factory/site/sort/line"))
    result = engine.ingest(dict(id="one", namespace="factory/site/sort/line", service="sorter",
                                version="v17", at=time(), message="WARN SPOOL_FULL user=private"))
    assert result["location"] == "sorter" and result["status"] == "symptom"
    assert result["next_checks"][0]["instruction"] == "Inspect available space"
    assert "private" not in json.dumps(result) and not result["possible_mechanism"]
