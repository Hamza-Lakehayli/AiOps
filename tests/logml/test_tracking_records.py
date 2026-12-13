from pathlib import Path

from logml.tracking_records import records


def test_frozen_protocols_keep_separate_denominators():
    values = {(row["experiment"], row["name"]): row for row in records(Path("artifacts/logml"))}
    v1 = values["bgl-v1", "rule"]["metrics"]
    v3 = values["bgl-v3", "rule"]["metrics"]
    assert (v1["matched_episodes"], v1["episodes_eligible"]) == (23, 155)
    assert (v3["actionable"], v3["episodes_covered"]) == (23, 78)
    qwen = [row["metrics"] for (group, _), row in values.items() if group == "bgl-qwen"]
    assert sum(row["valid"] for row in qwen) == 14
    assert sum(row["attempted"] for row in qwen) == 56
    assert "recall_covered" not in values["bgl-qwen", "test-complete"]["metrics"]
