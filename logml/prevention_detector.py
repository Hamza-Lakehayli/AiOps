"""Worker-only feature extraction, learning and incremental inference."""

import pickle
from collections import deque
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .detection_audit import next_episode
from .v6_evidence import digest, read, verify
from .worker_features import FEATURES, arrival_order, score_inputs_at_tick
from .worker_models import BOOSTING, rule_scores

EXTRA = ("backlog_s", "since_completion", "completion_missing", "zero_completion_intervals",
         "retry_ratio", "ratio_missing")
EXTENDED = FEATURES + EXTRA
LEARNED = ("logistic", "logistic_extra", "boosting", "boosting_extra")
METHODS = ("rule", *LEARNED)
VERSION = "fifo-v6.1"


def observe(logs, tick):
    data = score_inputs_at_tick(logs, tick)
    values = data["features"]
    if values is None:
        return dict(tick=tick, heartbeat=None, **data)
    unique = {}
    for row in sorted(logs, key=arrival_order):
        if row["ingested_at"] <= tick:
            unique.setdefault((row["instance_id"], row["event_id"]), row)
    by_time = {row["event_time"]: row for row in unique.values() if tick-900 <= row["event_time"] < tick}
    latest = max(by_time)
    backlog = idle = 0
    last = None
    for time in range(latest, tick-901, -30):
        if time not in by_time:
            break
        sample = by_time[time]
        if last is None and sample["completions"]:
            last = time
        if sample["queue_depth"] and latest-time == backlog:
            backlog += 30
            if not sample["completions"] and latest-time == idle*30:
                idle += 1
    denominator = values["arrivals_300"]
    values.update(backlog_s=backlog, since_completion=tick-last if last is not None else None,
                  completion_missing=int(last is None), zero_completion_intervals=idle,
                  retry_ratio=values["retry_count_300"]/denominator if denominator else None,
                  ratio_missing=int(not denominator))
    return dict(tick=tick, heartbeat=latest, **data)


def label(tick, truth):
    status, onset = next_episode(tick, truth["episodes"])
    if status == "ongoing":
        return None
    if onset is not None and onset <= tick+600:
        return int(onset-tick >= 120)
    return None if tick+720 > truth["observed_until"] else 0


def snapshots(logs, duration=5400):
    ordered = sorted(logs, key=arrival_order)
    return [observe(ordered, t) for t in range(0, duration+1, 60)]


def _matrix(rows):
    return np.asarray([[r["features"][key] for key in EXTENDED] for r in rows], dtype=float)


def fit_models(train, calibration, positive_runs):
    train, calibration = ([r for r in group if r["features"] and r["label"] is not None]
                          for group in (train, calibration))
    labels = np.asarray([r["label"] for r in train])
    ycal = np.asarray([r["label"] for r in calibration])
    if len(np.unique(labels)) != 2:
        raise ValueError("Training requires two classes")
    x = _matrix(train)
    medians = np.asarray([np.median(c[np.isfinite(c)]) if np.isfinite(c).any() else 0 for c in x.T])
    x = np.where(np.isnan(x), medians, x)
    qualified = positive_runs >= 20 and len(np.unique(ycal)) == 2
    if qualified:
        cal = _matrix(calibration)
        cal = np.where(np.isnan(cal), medians, cal)
    metadata = dict(version=VERSION, sklearn=sklearn.__version__, features=EXTENDED, fill=medians.tolist(),
                    training_ticks=len(labels), training_base_rate=float(labels.mean()), calibration_ticks=len(ycal),
                    calibration_positive_runs=positive_runs, calibrated=qualified, logistic="L2 C=1 lbfgs",
                    boosting=BOOSTING, calibration_method="sigmoid" if qualified else None,
                    target="next simulated FIFO stall, 120–600 s before onset")
    models = {}
    with threadpool_limits(limits=2):
        for name in LEARNED:
            size = len(EXTENDED if name.endswith("_extra") else FEATURES)
            model = (HistGradientBoostingClassifier(**BOOSTING) if name.startswith("boosting") else
                     make_pipeline(StandardScaler(), LogisticRegression(solver="lbfgs", max_iter=1000)))
            model.fit(x[:, :size], labels)
            calibration_model = None
            if qualified:
                margins = model.decision_function(cal[:, :size])
                calibration_model = LogisticRegression(solver="lbfgs").fit(margins[:, None], ycal)
            models[name] = (size, model, calibration_model)
    return metadata, models


def save_models(directory, fitted):
    metadata, models = fitted
    path = directory / "models.pkl"
    path.write_bytes(pickle.dumps(models, protocol=5))
    return {**metadata, "model_sha256": digest(path)}


def load_models(directory):
    directory = Path(directory)
    verify(directory)
    meta = read(directory / "report.json")["models"]
    path = directory / "models.pkl"
    if (meta["version"] != VERSION or meta["sklearn"] != sklearn.__version__
            or tuple(meta["features"]) != EXTENDED or digest(path) != meta["model_sha256"]):
        raise ValueError("Model version, feature order or hash mismatch")
    return meta, pickle.loads(path.read_bytes())


def score(rows, fitted, *, methods=METHODS):
    """Always reset the rule's two-tick history between instances."""
    for row, (age, eligible) in zip(rows, rule_scores(rows), strict=True):
        row["scores"] = dict.fromkeys(METHODS)
        row["scores"].update(rule=age, rule_eligible=eligible, probabilities=dict.fromkeys(METHODS))
    usable = [r for r in rows if r["features"]]
    if not usable or fitted is None:
        return rows
    meta, models = fitted
    x = _matrix(usable)
    x = np.where(np.isnan(x), meta["fill"], x)
    for name in methods:
        if name not in models:
            continue
        size, model, calibrator = models[name]
        margins = model.decision_function(x[:, :size])
        probabilities = calibrator.predict_proba(margins[:, None])[:, 1] if calibrator else None
        for i, row in enumerate(usable):
            row["scores"][name] = float(margins[i])
            if probabilities is not None:
                row["scores"]["probabilities"][name] = float(probabilities[i])
    return rows


class WorkerDetector:
    def __init__(self, fitted, method):
        self.fitted = fitted
        self.method = method
        self.history = deque(maxlen=2)

    def observe(self, logs, tick):
        if self.history and tick <= self.history[-1]["tick"]:
            raise ValueError("No retroactive updates")
        row = observe(logs, tick)
        self.history.append(row)
        # Preserve past rows: computing a new prediction must not mutate a published snapshot.
        return score([dict(item) for item in self.history], self.fitted, methods=[self.method])[-1]
