"""Train shared-sample BGL baselines and freeze validation-only thresholds."""

import hashlib
import json
import pickle
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score

from .bgl import write_json
from .windows import FEATURE_NAMES, HORIZON, SPLITS, json_rows, severity_rule_scores

NEGATIVES_PER_POSITIVE = 5
SAMPLE_SEED = 42
COOLDOWN_SECONDS = 300
FALSE_ALERTS_PER_LOCATION_DAY = 1.0
THRESHOLD_GRID_SIZE = 51
FOREST_PARAMETERS = {
    "n_estimators": 120,
    "max_depth": 10,
    "min_samples_leaf": 5,
    "max_features": 0.5,
    "class_weight": "balanced_subsample",
    "random_state": 42,
    "n_jobs": 2,
}


@dataclass
class Predictions:
    locations: list
    timestamps: np.ndarray
    labels: np.ndarray
    episode_starts: np.ndarray
    scores: np.ndarray


def _sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def select_train_indices(target_path, row_count, ratio=NEGATIVES_PER_POSITIVE, seed=SAMPLE_SEED):
    """Keep all positives and deterministically sample at most ratio negatives."""
    labels = np.empty(row_count, dtype=np.int8)
    seen = 0
    for index, row in enumerate(json_rows(target_path)):
        if index >= row_count:
            raise ValueError(f"More target rows than declared: {target_path}")
        labels[index] = int(row[2])
        seen = index + 1
    if seen != row_count:
        raise ValueError(f"Target row count mismatch in {target_path}: {seen} != {row_count}")
    positives = np.flatnonzero(labels == 1)
    negatives = np.flatnonzero(labels == 0)
    if not len(positives) or not len(negatives):
        raise ValueError("Training split must contain positive and negative windows.")
    keep = min(len(negatives), ratio * len(positives))
    sampled = np.random.default_rng(seed).choice(negatives, size=keep, replace=False)
    selected = np.sort(np.concatenate((positives, sampled))).astype(np.int64)
    return selected, labels, len(positives), len(negatives)


def _collect_training(out, selected, labels):
    selected_set = set(map(int, selected))
    x_structured = np.empty((len(selected), len(FEATURE_NAMES)), dtype=np.float32)
    y = labels[selected].copy()
    locations, timestamps, future_episodes = [], [], []
    write_index = 0
    with (out / "decisions.train.jsonl").open(encoding="utf-8") as decisions, (
        out / "targets.train.jsonl"
    ).open(encoding="utf-8") as targets:
        for row_index, (decision_line, target_line) in enumerate(zip(decisions, targets, strict=True)):
            if row_index not in selected_set:
                continue
            decision = json.loads(decision_line)
            target = json.loads(target_line)
            if decision[:2] != target[:2] or int(target[2]) != int(y[write_index]):
                raise ValueError(f"Train decision/target key mismatch at row {row_index}")
            x_structured[write_index] = decision[2]
            locations.append(decision[0])
            timestamps.append(decision[1])
            future_episodes.append(-1 if target[3] is None else target[3])
            write_index += 1
    if write_index != len(selected):
        raise ValueError(f"Missing sampled training rows: {write_index} != {len(selected)}")
    return (
        x_structured, y, np.asarray(locations, dtype=str),
        np.asarray(timestamps, dtype=np.int64),
        np.asarray(future_episodes, dtype=np.int64),
    )


def _score_split(out, split, model=None, hybrid=False, batch_size=8192):
    split_info = json.loads((out / "splits.json").read_text(encoding="utf-8"))
    count = split_info["counts"][split]["windows"]
    embeddings = None
    if hybrid:
        embedding_path = out / f"embeddings.{split}.f32.npy"
        embeddings = np.load(embedding_path, mmap_mode="r")
        if embeddings.shape != (count, 384):
            raise ValueError(f"Embedding shape mismatch for {split}: {embeddings.shape}")
    locations = []
    timestamps = np.empty(count, dtype=np.int64)
    labels = np.empty(count, dtype=np.int8)
    episode_starts = np.full(count, -1, dtype=np.int64)
    scores = np.empty(count, dtype=np.float32)
    index = 0
    batch_x, batch_rows = [], []

    def predict_batch(start):
        structured = np.asarray(batch_x, dtype=np.float32)
        if model is None:
            return severity_rule_scores(structured).astype(np.float32)
        x = np.concatenate((structured, embeddings[start : start + len(structured)]), axis=1) if hybrid else structured
        positive = np.flatnonzero(model.classes_ == 1)
        if len(positive) != 1:
            raise ValueError("Classifier lacks exactly one positive class (1).")
        return model.predict_proba(x)[:, positive[0]].astype(np.float32)

    decision_path, target_path = out / f"decisions.{split}.jsonl", out / f"targets.{split}.jsonl"
    with decision_path.open(encoding="utf-8") as decisions, target_path.open(encoding="utf-8") as targets:
        for decision_line, target_line in zip(decisions, targets, strict=True):
            decision, target = json.loads(decision_line), json.loads(target_line)
            if decision[:2] != target[:2]:
                raise ValueError(f"{split} decision/target key mismatch at row {index}")
            batch_x.append(decision[2])
            batch_rows.append((decision[0], decision[1], int(target[2]), target[3]))
            if len(batch_x) == batch_size:
                start = index
                scores[start : start + len(batch_x)] = predict_batch(start)
                for offset, row in enumerate(batch_rows, start=start):
                    locations.append(row[0])
                    timestamps[offset] = row[1]
                    labels[offset] = row[2]
                    episode_starts[offset] = -1 if row[3] is None else row[3]
                index = start + len(batch_x)
                batch_x.clear()
                batch_rows.clear()
        if batch_x:
            start = index
            scores[start : start + len(batch_x)] = predict_batch(start)
            for offset, row in enumerate(batch_rows, start=start):
                locations.append(row[0])
                timestamps[offset] = row[1]
                labels[offset] = row[2]
                episode_starts[offset] = -1 if row[3] is None else row[3]
            index += len(batch_x)
    if index != count:
        raise ValueError(f"{split} row count mismatch: {index} != {count}")
    return Predictions(locations, timestamps, labels, episode_starts, scores)


def _candidate_thresholds(scores):
    values = np.asarray(scores, dtype=np.float64)
    values = values[np.isfinite(values)]
    if not len(values):
        return np.asarray([0.0])
    unique = np.unique(values)
    if len(unique) > THRESHOLD_GRID_SIZE:
        unique = np.unique(np.quantile(
            values, np.linspace(0, 1, THRESHOLD_GRID_SIZE), method="nearest"
        ))
    # This final value implements the explicit "never alert" option.
    return np.append(unique, np.nextafter(np.max(values), np.inf))


def evaluate_threshold(predictions, threshold, eligible_episodes, monitored_location_days,
                       cooldown=COOLDOWN_SECONDS, horizon=HORIZON):
    last_notification = {}
    matched = set()
    leads = []
    false_notifications = 0
    notification_count = 0
    for location, timestamp, score, episode_start in zip(
        predictions.locations, predictions.timestamps, predictions.scores,
        predictions.episode_starts, strict=True,
    ):
        if score < threshold:
            continue
        previous = last_notification.get(location)
        if previous is not None and timestamp - previous < cooldown:
            continue
        last_notification[location] = timestamp
        notification_count += 1
        if episode_start > timestamp and episode_start < timestamp + horizon:
            key = (location, int(episode_start))
            if key not in matched:
                matched.add(key)
                leads.append(int(episode_start - timestamp))
                continue
        false_notifications += 1
    budget = int(monitored_location_days * FALSE_ALERTS_PER_LOCATION_DAY)
    return {
        "threshold": float(threshold),
        "eligible_episodes": int(eligible_episodes),
        "matched_episodes": len(matched),
        "episode_recall": len(matched) / eligible_episodes if eligible_episodes else None,
        "false_notifications": false_notifications,
        "monitored_location_days": int(monitored_location_days),
        "false_notification_budget": budget,
        "within_budget": false_notifications <= budget,
        "notification_count": notification_count,
        "median_lead_seconds": float(np.median(leads)) if leads else None,
    }


def choose_threshold(predictions, eligible_episodes, monitored_location_days):
    candidates = _candidate_thresholds(predictions.scores)
    valid = [
        result for threshold in candidates
        if (result := evaluate_threshold(
            predictions, threshold, eligible_episodes, monitored_location_days
        ))["within_budget"]
    ]
    if not valid:
        raise ValueError("No validation threshold satisfies the false-notification budget.")
    # Maximize episode recall; tie-break by fewer false notifications, then higher threshold.
    return max(
        valid,
        key=lambda result: (
            -1.0 if result["episode_recall"] is None else result["episode_recall"],
            -result["false_notifications"],
            result["threshold"],
        ),
    )


def _eligible_episode_count(out, split):
    return sum(1 for row in json_rows(out / f"episodes.{split}.jsonl") if bool(row[4]))


def _atomic_pickle(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("wb") as stream:
        pickle.dump(value, stream, protocol=pickle.HIGHEST_PROTOCOL)
    tmp.replace(path)
    return _sha256(path)


def _write_validation_scores(out, scored):
    path = out / "scores.validation.jsonl"
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        for i, location in enumerate(scored["rule"].locations):
            row = [
                location, int(scored["rule"].timestamps[i]), int(scored["rule"].labels[i]),
                None if scored["rule"].episode_starts[i] < 0 else int(scored["rule"].episode_starts[i]),
                float(scored["rule"].scores[i]), float(scored["structured"].scores[i]),
                float(scored["hybrid"].scores[i]),
            ]
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    tmp.replace(path)


def train_models(out, n_estimators=None):
    out = Path(out)
    splits = json.loads((out / "splits.json").read_text(encoding="utf-8"))
    embeddings_manifest = json.loads((out / "embedding_manifest.json").read_text(encoding="utf-8"))
    if embeddings_manifest["dimensions"] != 384:
        raise ValueError("Unexpected embedding dimension.")
    model_parameters = dict(FOREST_PARAMETERS)
    if n_estimators is not None:
        model_parameters["n_estimators"] = n_estimators
    indices, train_y_all, n_positive, n_negative = select_train_indices(
        out / "targets.train.jsonl", splits["counts"]["train"]["windows"]
    )
    x_train, y_train, locations, timestamps, future = _collect_training(out, indices, train_y_all)
    if not np.any(y_train == 0) or not np.any(y_train == 1):
        raise ValueError("Sampled training set must contain both classes.")
    positive_count = int(np.sum(y_train == 1))
    negative_count = int(np.sum(y_train == 0))
    if negative_count > NEGATIVES_PER_POSITIVE * positive_count:
        raise ValueError("Negative sampling exceeded the configured ratio.")
    if len(x_train) != len(indices) or len(locations) != len(indices):
        raise ValueError("Sample keys and structured training features are misaligned.")
    train_embeddings = np.load(out / "embeddings.train.f32.npy", mmap_mode="r")
    if train_embeddings.shape != (len(train_y_all), 384):
        raise ValueError("Training embedding rows do not align with targets.")
    x_hybrid = np.concatenate((x_train, np.asarray(train_embeddings[indices])), axis=1)

    structured_model = RandomForestClassifier(**model_parameters)
    structured_model.fit(x_train, y_train)
    hybrid_model = RandomForestClassifier(**model_parameters)
    hybrid_model.fit(x_hybrid, y_train)

    model_hashes = {
        "structured": _atomic_pickle(out / "forest-structured.pkl", structured_model),
        "hybrid": _atomic_pickle(out / "forest-hybrid.pkl", hybrid_model),
    }
    score_rule = _score_split(out, "validation")
    score_structured = _score_split(out, "validation", structured_model)
    score_hybrid = _score_split(out, "validation", hybrid_model, hybrid=True)
    scored = {"rule": score_rule, "structured": score_structured, "hybrid": score_hybrid}
    eligible = _eligible_episode_count(out, "validation")
    monitored_days = splits["counts"]["validation"]["monitored_location_days"]
    thresholds = {
        name: choose_threshold(pred, eligible, monitored_days)
        for name, pred in scored.items()
    }
    _write_validation_scores(out, scored)

    key_path = out / "training-sample.jsonl"
    tmp = key_path.with_suffix(key_path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as stream:
        for loc, ts, label, episode in zip(locations, timestamps, y_train, future, strict=True):
            stream.write(json.dumps(
                [str(loc), int(ts), int(label), None if episode < 0 else int(episode)],
                separators=(",", ":"),
            ) + "\n")
    tmp.replace(key_path)

    try:
        import sklearn

        sklearn_version = sklearn.__version__
    except ImportError:
        sklearn_version = "unknown"
    manifest = {
        "status": "trained",
        "target": splits["target"],
        "target_semantics": "future BGL alert episode, not server crash",
        "cohort_percent": splits["cohort_percent"],
        "bounds": splits["bounds"],
        "feature_names": list(FEATURE_NAMES),
        "embedding": {
            "model": embeddings_manifest["model"],
            "revision": embeddings_manifest["revision"],
            "dimensions": embeddings_manifest["dimensions"],
            "normalizer": embeddings_manifest["normalizer"],
        },
        "forest_parameters": model_parameters,
        "training": {
            "seed": SAMPLE_SEED, "negative_positive_cap": NEGATIVES_PER_POSITIVE,
            "available_positive_windows": n_positive, "available_negative_windows": n_negative,
            "sample_positive_windows": positive_count, "sample_negative_windows": negative_count,
            "sample_rows": len(indices), "sample_keys_sha256": _sha256(key_path),
        },
        "models": {
            "structured": {"file": "forest-structured.pkl", "sha256": model_hashes["structured"]},
            "hybrid": {"file": "forest-hybrid.pkl", "sha256": model_hashes["hybrid"]},
        },
        "threshold_policy": {
            "budget_false_notifications_per_location_day": FALSE_ALERTS_PER_LOCATION_DAY,
            "cooldown_seconds": COOLDOWN_SECONDS, "horizon_seconds": HORIZON,
            "candidate_method": f"up to {THRESHOLD_GRID_SIZE} validation-score quantiles plus never-alert",
            "selection": "maximum episode recall within budget; tie-break fewer false notifications, then higher threshold",
        },
        "validation_thresholds": thresholds,
        "validation_pr_auc": {
            name: float(average_precision_score(pred.labels, pred.scores))
            if np.unique(pred.labels).size == 2 else None
            for name, pred in scored.items()
        },
        "versions": {"scikit_learn": sklearn_version, "numpy": np.__version__},
        "validation_scores_sha256": _sha256(out / "scores.validation.jsonl"),
    }
    write_json(out / "frozen_model_manifest.json", manifest)
    return manifest
