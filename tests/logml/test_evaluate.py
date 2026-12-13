import csv
import json

import numpy as np

from logml.evaluate import build_prediction_trace, _write_predictions
from logml.models import Predictions, evaluate_threshold


def test_trace_counts_only_strictly_early_and_credits_an_episode_once():
    predictions = Predictions(
        locations=["a", "a", "a", "b"],
        timestamps=np.array([0, 60, 300, 100]),
        labels=np.array([1, 1, 0, 1], dtype=np.int8),
        episode_starts=np.array([200, 200, -1, 100]),
        scores=np.array([0.9, 0.8, 0.9, 0.9], dtype=np.float32),
    )
    trace = build_prediction_trace(predictions, 0.5)
    assert trace["matched_episodes"] == 1
    assert trace["false_notifications"] == 2
    assert trace["median_lead_seconds"] == 200
    assert trace["rows"][0]["outcome"] == "early_warning"
    assert trace["rows"][1]["outcome"] == "cooldown_suppressed"
    assert trace["rows"][2]["outcome"] == "no_episode_in_horizon"
    assert trace["rows"][3]["outcome"] == "at_episode_start_not_early"

    summary = evaluate_threshold(predictions, 0.5, 2, 2)
    assert summary["matched_episodes"] == trace["matched_episodes"]
    assert summary["false_notifications"] == trace["false_notifications"]


def test_predictions_csv_uses_utc_and_expected_columns(tmp_path):
    predictions = Predictions(
        locations=["R02"], timestamps=np.array([0]), labels=np.array([1], dtype=np.int8),
        episode_starts=np.array([60]), scores=np.array([0.75], dtype=np.float32),
    )
    trace = build_prediction_trace(predictions, 0.5)
    path = tmp_path / "predictions.csv"
    _write_predictions(path, {"rule": trace})
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["timestamp_utc"].endswith("+00:00")
    assert rows[0]["notify"] == "true"
    assert rows[0]["lead_seconds"] == "60"
    assert rows[0]["variant"] == "rule"
