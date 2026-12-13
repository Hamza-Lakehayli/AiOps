import json

import pytest

from logml import worker_sim
from logml.worker_benchmark import run_experiment


def test_experiment_publishes_sealed_scoring_and_replay_without_kafka(tmp_path, monkeypatch):
    specs = [spec for spec in worker_sim.workload_specs()
             if spec["intensity"] == worker_sim.INTENSITIES[0]
             and spec["capacity"] in ("normal", "brief", "interrupted")
             and spec["repeat"] in (0, 10, 14, 17)]
    monkeypatch.setattr(worker_sim, "workload_specs", lambda: iter(specs))
    output = tmp_path / "experiment"
    report = run_experiment(output)
    replay = json.loads((output / "replay.json").read_text(encoding="utf-8"))
    assert report["runs"] == len(specs)
    assert replay["parity_runs"] == 9
    assert set(replay["examples"]) == {"stall", "no_stall", "benign_recovery"}
    assert report["models"]["calibration"]["disabled"]
    assert all(not ready for ready in report["probability_display"].values())
    assert run_experiment(output)["policy_sha256"] == report["policy_sha256"]
    path = output / "corpus/test/logs.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write("changed")
    with pytest.raises(ValueError, match="different inputs or results"):
        run_experiment(output)
