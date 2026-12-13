"""Raw worker scores and independent sigmoid calibration."""

import numpy as np
from sklearn import __version__ as sklearn_version
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .worker_features import FEATURE_VERSION, FEATURES, STEP

METHODS = ("rule", "logistic", "boosting")
RULE_THRESHOLDS = (30, 60, 90, 120)
MODEL_VERSION = 1
CALIBRATOR_VERSION = "sigmoid-v1"
BOOSTING = dict(max_depth=3, max_iter=100, learning_rate=0.05, early_stopping=False, random_state=42)


def rule_scores(rows):
    """The score is age in seconds; the crossing also needs a sustained trend."""
    previous_tick, previous_trend = None, False
    for row in rows:
        features = row["features"]
        trend = bool(features and features["balance_60"] > 0 and (features["age_delta_60"] or 0) > 0)
        eligible = trend and previous_trend and row["tick"] - previous_tick == STEP
        yield ((features["oldest_wait_s"] if features else None), eligible)
        previous_tick, previous_trend = row["tick"], trend


def matrix(rows):
    return np.asarray([[row["features"][key] for key in FEATURES] for row in rows], dtype=float)


def fit_models(train, calibration, *, calibration_stall_runs, provenance):
    train = [row for row in train if row["features"] is not None and row["label"] is not None]
    calibration = [row for row in calibration if row["features"] is not None and row["label"] is not None]
    labels = [row["label"] for row in train]
    cal_labels = [row["label"] for row in calibration]
    models, calibrators = {}, {}
    metadata = dict(version=MODEL_VERSION, feature_version=FEATURE_VERSION, features=FEATURES,
                    sklearn=sklearn_version, provenance=provenance, training_rows=len(train),
                    train_base_rate=float(np.mean(labels)) if labels else None,
                    calibration=dict(version=CALIBRATOR_VERSION, rows=len(calibration),
                                     base_rate=float(np.mean(cal_labels)) if cal_labels else None,
                                     distinct_stall_runs=calibration_stall_runs),
                    methods=dict(rule=dict(thresholds=RULE_THRESHOLDS, unit="seconds"),
                                 logistic=dict(C=1, regularization="L2", solver="lbfgs"),
                                 boosting=BOOSTING.copy()))
    if len(set(labels)) < 2:
        metadata["learned_disabled"] = "train_requires_two_classes"
        return models, calibrators, None, metadata

    train_values = matrix(train)
    # Missing short-window changes use the same train-only filling for both models.
    medians = np.array([np.median(column[np.isfinite(column)]) if np.isfinite(column).any() else 0
                        for column in train_values.T])
    values = np.where(np.isnan(train_values), medians, train_values)
    metadata["training_fill"] = medians.tolist()
    models = {"logistic": make_pipeline(StandardScaler(), LogisticRegression(solver="lbfgs", max_iter=1000)),
              "boosting": HistGradientBoostingClassifier(**BOOSTING)}
    qualified = len(set(cal_labels)) == 2 and calibration_stall_runs >= 20
    with threadpool_limits(limits=2):
        for name, model in models.items():
            model.fit(values, labels)
            if qualified:
                cal_values = matrix(calibration)
                margin = model.decision_function(np.where(np.isnan(cal_values), medians, cal_values))
                calibrators[name] = LogisticRegression(solver="lbfgs").fit(margin.reshape(-1, 1), cal_labels)
    if not qualified:
        metadata["calibration"]["disabled"] = "requires_two_classes_and_twenty_stall_runs"
    return models, calibrators, medians, metadata


def score_rows(rows, fitted):
    models, calibrators, medians, _ = fitted
    scores = [dict(rule=age, rule_eligible=eligible, logistic=None, boosting=None,
                   probabilities={name: None for name in METHODS}) for age, eligible in rule_scores(rows)]
    indices = [index for index, row in enumerate(rows) if row["features"] is not None]
    if not indices or not models:
        return scores
    values = matrix([rows[index] for index in indices])
    values = np.where(np.isnan(values), medians, values)
    for name, model in models.items():
        margins = model.decision_function(values)
        calibrator = calibrators.get(name)
        probabilities = calibrator.predict_proba(margins.reshape(-1, 1))[:, 1] if calibrator is not None else None
        for offset, index in enumerate(indices):
            scores[index][name] = float(margins[offset])
            if probabilities is not None:
                scores[index]["probabilities"][name] = float(probabilities[offset])
    return scores
