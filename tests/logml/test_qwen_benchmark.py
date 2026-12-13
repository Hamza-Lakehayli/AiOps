import pytest

from logml.qwen_benchmark import complete_panel, completion, compare_cases, read_checkpoint


def test_complete_panel_preserves_day_boundaries_and_budget():
    keys = {("node", 599), ("node", 600), ("node", 660), ("node", 85800),
            ("other", 600), ("other", 660), ("other", 720)}
    chosen = complete_panel(keys, "test", 2)
    assert chosen == complete_panel(set(reversed(sorted(keys))), "test", 2)
    assert chosen == {"days": [["node", 0]], "keys": [["node", 600], ["node", 660]]}


def test_checkpoint_recovers_truncated_line_and_refuses_other_work(tmp_path):
    path = tmp_path / "qwen.jsonl"
    path.write_bytes(b'{"location":"a","tick":600,"provenance":"abc"}\n{"location"')
    assert list(read_checkpoint(path, "abc")) == [("a", 600)]
    assert path.read_bytes().endswith(b"\n")
    with pytest.raises(ValueError, match="mixed provenance"):
        read_checkpoint(path, "other")


def test_abstentions_and_unattempted_have_distinct_completion():
    result = completion([("one", 600), ("one", 660)],
                        {("one", 600): {"result": {"status": "valid", "decision": "abstain", "seconds": 2}}})
    assert (result["planned"], result["attempted"], result["abstentions"]) == (2, 1, 1)
    frozen = {"models": {}, "policies": {}}
    report = compare_cases({}, frozen, {})
    assert report["matched"]["qwen"]["positive"] == 0
