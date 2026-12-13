import json

import numpy as np

from logml.models import (
    Predictions,
    _score_split,
    _candidate_thresholds,
    choose_threshold,
    evaluate_threshold,
    select_train_indices,
)


def _write_targets(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_negative_sampling_is_seeded_and_bounded(tmp_path):
    target = tmp_path / "targets.jsonl"
    _write_targets(target, [[f"l{i}", i, int(i in {1, 5}), None] for i in range(20)])
    first, labels, positives, negatives = select_train_indices(target, 20, ratio=2, seed=42)
    second, _, _, _ = select_train_indices(target, 20, ratio=2, seed=42)
    np.testing.assert_array_equal(first, second)
    assert positives == 2 and negatives == 18
    assert int(labels[first].sum()) == 2
    assert len(first) == 6


def test_split_scoring_writes_the_first_full_batch_at_zero(tmp_path):
    (tmp_path / "splits.json").write_text(json.dumps({"counts": {"validation": {"windows": 2}}}))
    (tmp_path / "decisions.validation.jsonl").write_text(
        '[\"a\",100,[1,0,0,0,0,0,1,0.0,0]]\n'
        '[\"b\",160,[2,1,0,0,0,0,1,0.0,0]]\n'
    )
    (tmp_path / "targets.validation.jsonl").write_text(
        '[\"a\",100,1,200]\n'
        '[\"b\",160,0,null]\n'
    )

    class DummyModel:
        classes_ = np.array([0, 1])

        def predict_proba(self, data):
            p = data[:, 0] / 2.0
            return np.column_stack((1.0 - p, p))

    result = _score_split(tmp_path, "validation", DummyModel(), batch_size=1)
    assert result.locations == ["a", "b"]
    np.testing.assert_array_equal(result.timestamps, [100, 160])
    np.testing.assert_array_equal(result.scores, [0.5, 1.0])


def test_cooldown_and_episode_matching_credit_each_episode_once():
    rows = Predictions(
        locations=["a", "a", "a", "a"],
        timestamps=np.array([0, 60, 300, 360]),
        labels=np.array([1, 1, 0, 0], dtype=np.int8),
        episode_starts=np.array([200, 200, -1, -1]),
        scores=np.array([0.9, 0.8, 0.9, 0.9], dtype=np.float32),
    )
    result = evaluate_threshold(rows, 0.5, eligible_episodes=1, monitored_location_days=1)
    assert result["notification_count"] == 2
    assert result["matched_episodes"] == 1
    assert result["false_notifications"] == 1
    assert result["median_lead_seconds"] == 200


def test_warning_at_episode_start_is_not_credited_as_early_warning():
    rows = Predictions(
        locations=["a"],
        timestamps=np.array([100]),
        labels=np.array([1], dtype=np.int8),
        episode_starts=np.array([100]),
        scores=np.array([0.9], dtype=np.float32),
    )
    result = evaluate_threshold(rows, 0.5, eligible_episodes=1, monitored_location_days=1)
    assert result["matched_episodes"] == 0
    assert result["false_notifications"] == 1


def test_validation_threshold_obeys_budget_and_includes_never_alert():
    rows = Predictions(
        locations=["a", "a", "b", "b"],
        timestamps=np.array([0, 60, 0, 60]),
        labels=np.array([1, 1, 0, 0], dtype=np.int8),
        episode_starts=np.array([300, 300, -1, -1]),
        scores=np.array([0.8, 0.7, 0.9, 0.1], dtype=np.float32),
    )
    candidates = _candidate_thresholds(rows.scores)
    assert candidates[-1] > rows.scores.max()
    selected = choose_threshold(rows, eligible_episodes=1, monitored_location_days=2)
    assert selected["within_budget"]
    assert selected["matched_episodes"] == 1
    assert selected["false_notifications"] <= 1
