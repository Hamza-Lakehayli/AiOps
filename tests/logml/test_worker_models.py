from logml.worker_features import FEATURES
from logml.worker_models import fit_models, rule_scores, score_rows


def row(tick, age, label=0):
    features = dict.fromkeys(FEATURES, 0)
    features.update(oldest_wait_s=age, age_delta_60=4, balance_60=2)
    return dict(tick=tick, features=features, label=label)


def test_rule_requires_consecutive_usable_ticks_and_scores_seconds():
    rows = [row(900, 25), row(960, 66), dict(tick=1020, features=None), row(1080, 120)]
    assert list(rule_scores(rows)) == [(25, False), (66, True), (None, False), (120, False)]


def test_models_use_observations_without_labels_at_prediction_and_guard_calibration():
    rows = [row(index * 60, index, index >= 30) for index in range(60)]
    fitted = fit_models(rows, rows, calibration_stall_runs=19, provenance={})
    outputs = score_rows(rows, fitted)
    assert outputs == score_rows([{**item, "label": None} for item in rows], fitted)
    assert all(result["probabilities"]["logistic"] is None for result in outputs)
    calibrated = fit_models(rows, rows, calibration_stall_runs=20, provenance={})
    assert all(0 <= result["probabilities"]["boosting"] <= 1 for result in score_rows(rows, calibrated))
    disabled = fit_models(rows[:10], rows, calibration_stall_runs=20, provenance={})
    assert disabled[3]["learned_disabled"] == "train_requires_two_classes"
    assert score_rows(rows, disabled)[0]["logistic"] is None
