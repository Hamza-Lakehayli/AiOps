import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from logml.early_warning import evaluate, load_frozen, replay, score_features, train
from logml.early_warning_data import iter_labelled_rows
from logml.windows import FEATURE_NAMES, iter_decisions


@pytest.fixture
def tiny_artifacts(tmp_path):
    windows = {"train": (0, 4800), "validation": (4800, 9600), "test": (9600, 14400)}
    counts = {}
    with closing(sqlite3.connect(tmp_path / "bgl.sqlite")) as db:
        db.execute("CREATE TABLE events (event_id TEXT, ts INTEGER, location TEXT, level TEXT, component TEXT, message TEXT)")
        for index, (split, (start, end)) in enumerate(windows.items()):
            ts = start + 1861
            events = [(ts, "INFO", "a", "hello")]
            db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)", (str(index), ts, "node", *events[0][1:]))
            rows = [["node", tick, values] for tick, values in iter_decisions(events) if tick + 600 <= end]
            counts[split] = {"windows": len(rows)}
            (tmp_path / f"decisions.{split}.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            (tmp_path / f"episodes.{split}.jsonl").write_text(
                json.dumps(["node", start + 2101, start + 2160]) + "\n", encoding="utf-8")
        db.commit()
    (tmp_path / "splits.json").write_text(json.dumps({
        "bounds": windows, "counts": counts, "cohort_percent": 100,
        "window_seconds": 1800, "step_seconds": 60, "horizon_seconds": 600,
        "numeric_features": FEATURE_NAMES,
    }), encoding="utf-8")
    return tmp_path


def test_fitting_does_not_open_test_or_saved_predictions(tiny_artifacts, monkeypatch):
    original_open = Path.open

    def guarded_open(path, *args, **kwargs):
        assert ".test." not in path.name and path.name != "predictions.csv"
        return original_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", guarded_open)
        assert train(tiny_artifacts)["status"] == "frozen"
    assert evaluate(tiny_artifacts)["status"] == "retrospective_comparison"
    assert (tiny_artifacts / "early-warning" / "warnings.test.jsonl").is_file()


def test_invalid_manifest_and_modified_training_inputs_are_rejected(tiny_artifacts):
    manifest = train(tiny_artifacts)
    inputs = tiny_artifacts / "episodes.validation.jsonl"
    inputs.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="Frozen training input changed"):
        evaluate(tiny_artifacts)
    manifest["feature_names"].reverse()
    (tiny_artifacts / "early-warning" / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValueError, match="feature or evaluation contract"):
        load_frozen(tiny_artifacts)


def test_single_class_training_cannot_be_frozen(tiny_artifacts):
    (tiny_artifacts / "episodes.train.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="both positive and negative"):
        train(tiny_artifacts)
    assert not (tiny_artifacts / "early-warning" / "manifest.json").exists()


def test_replay_is_causal_and_matches_batch_without_reading_labels(tiny_artifacts, monkeypatch):
    manifest = train(tiny_artifacts)
    batch = list(iter_labelled_rows(tiny_artifacts, "test"))
    scores = score_features([row[2] for row in batch], manifest["models"])
    expected = {row[1]: {name: score[i] for name, score in scores.items()}
                for i, row in enumerate(batch)}
    scenario = tiny_artifacts / "scenario.json"
    scenario.write_text(json.dumps({"location": "node", "warmup_start_epoch": 9600,
                                    "visible_start_epoch": 11400, "visible_end_epoch_exclusive": 13800,
                                    "comparison_epoch": 11520, "window_seconds": 1800,
                                    "step_seconds": 60}), encoding="utf-8")
    original_open = Path.open

    def guarded_open(path, *args, **kwargs):
        assert path.name in {"scenario.json", "manifest.json"}
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    first = list(replay(tiny_artifacts, scenario))
    assert first[0]["target"] == "bgl_future_alert_episode"
    assert 11760 in {row["timestamp"] for row in first}  # label filter is evaluation-only
    assert set(expected) & {row["timestamp"] for row in first}
    for row in first:
        if row["timestamp"] in expected:
            assert row["scores"] == pytest.approx(expected[row["timestamp"]], abs=1e-6)

    cutoff = first[0]["timestamp"]
    with closing(sqlite3.connect(tiny_artifacts / "bgl.sqlite")) as db:
        db.executemany("INSERT INTO events VALUES (?, ?, 'node', 'FATAL', 'b', 'late')",
                       [("at-tick", cutoff), ("later", cutoff + 1)])
        db.commit()
    assert next(replay(tiny_artifacts, scenario)) == first[0]
