"""Train and reproduce the retrospective BGL early-warning experiment."""

import argparse
import hashlib
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import sklearn
from scipy.special import expit
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .bgl import write_json
from .early_warning_data import (
    BASE_FEATURES, FEATURE_NAMES, MIN_LEAD, RECENT_WINDOW,
    iter_feature_rows, iter_labelled_rows, load_episodes,
)
from .early_warning_metrics import BUDGET, COOLDOWN, QUANTILES, evaluate_warnings, paired_recall_interval, select_threshold
from .windows import HORIZON, STEP, WINDOW

TARGET = "bgl_future_alert_episode"
MODEL_SIZES = {"structured": len(BASE_FEATURES), "recent": len(FEATURE_NAMES)}
TRAINING_FILES = (
    "splits.json", "decisions.train.jsonl", "episodes.train.jsonl",
    "decisions.validation.jsonl", "episodes.validation.jsonl",
)
PROTOCOL = {
    "window_seconds": WINDOW, "step_seconds": STEP, "recent_window_seconds": RECENT_WINDOW,
    "exclusive_horizon_seconds": HORIZON, "minimum_lead_seconds": MIN_LEAD,
    "cooldown_seconds": COOLDOWN, "non_actionable_budget_per_location_day": BUDGET,
    "model_threshold_quantiles": QUANTILES, "include_active_episodes_in_evaluation": False,
}


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _matrix(artifacts, split, *, keep_keys):
    info = json.loads((artifacts / "splits.json").read_text(encoding="utf-8"))
    count = info["counts"][split]["windows"]
    features = np.empty((count, len(FEATURE_NAMES)), dtype=np.float64)
    labels = np.empty(count, dtype=np.bool_)
    keys = [] if keep_keys else None
    size = 0
    for location, tick, values, onset in iter_labelled_rows(artifacts, split):
        features[size] = values
        labels[size] = onset is not None
        if keep_keys:
            keys.append((location, tick, onset))
        size += 1
    return features[:size], labels[:size], keys


def _require_two_classes(labels, split):
    if not labels.any() or labels.all():
        raise ValueError(f"Insufficient data in {split}: both positive and negative decisions are required")


def _fit(features, labels):
    scaler = StandardScaler()
    normalized = scaler.fit_transform(features)
    classifier = LogisticRegression(class_weight="balanced", C=1, solver="lbfgs", max_iter=2000)
    with threadpool_limits(limits=2), warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        classifier.fit(normalized, labels)
    return {"mean": scaler.mean_.tolist(), "scale": scaler.scale_.tolist(),
            "coefficients": classifier.coef_[0].tolist(), "intercept": float(classifier.intercept_[0])}


def score_features(features, models):
    """Use the same frozen numeric scorer for both offline and replay decisions."""
    features = np.asarray(features, dtype=np.float64)
    scores = {"rule": features[:, 1:6].sum(axis=1)}
    with threadpool_limits(limits=2):
        for name, size in MODEL_SIZES.items():
            scores[name] = score_logistic(features[:, :size], models[name])
    return scores


def score_logistic(features, model):
    normalized = (features - model["mean"]) / model["scale"]
    return expit(normalized @ model["coefficients"] + model["intercept"])


def _episode_keys(artifacts, split):
    return [(location, start) for location, start, _ in load_episodes(artifacts, split)]


def train(artifacts):
    artifacts = Path(artifacts)
    hashes = {name: _hash(artifacts / name) for name in TRAINING_FILES}
    training, labels, _ = _matrix(artifacts, "train", keep_keys=False)
    _require_two_classes(labels, "train")
    models = {name: _fit(training[:, :size], labels) for name, size in MODEL_SIZES.items()}
    train_count = len(labels)
    del training, labels
    validation, labels, keys = _matrix(artifacts, "validation", keep_keys=True)
    _require_two_classes(labels, "validation")
    episodes = _episode_keys(artifacts, "validation")
    policies = {
        name: {**select_threshold(keys, scores, episodes, integer_rule=name == "rule")}
        for name, scores in score_features(validation, models).items()
    }
    candidate = max(MODEL_SIZES, key=lambda name: (
        policies[name]["actionable"], -policies[name]["warnings"], -MODEL_SIZES[name],
    ))
    if any(_hash(artifacts / name) != digest for name, digest in hashes.items()):
        raise ValueError("Training inputs changed before freeze")
    manifest = {
        "version": 1, "status": "frozen", "target": TARGET,
        "feature_names": list(FEATURE_NAMES), "protocol": PROTOCOL,
        "input_sha256": hashes, "candidate": candidate, "models": models,
        "policies": {name: {**policy, "disabled": policy["threshold"] is None}
                     for name, policy in policies.items()},
        "training_decisions": train_count, "validation_decisions": len(keys), "training_sample": "all_eligible",
        "versions": {"numpy": np.__version__, "scikit_learn": sklearn.__version__},
    }
    out = artifacts / "early-warning"
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "manifest.json", manifest)
    return manifest


def load_frozen(artifacts):
    path = Path(artifacts) / "early-warning" / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (manifest.get("version"), manifest.get("status"), manifest.get("target")) != (1, "frozen", TARGET) or (
        manifest.get("feature_names") != list(FEATURE_NAMES) or manifest.get("protocol") != PROTOCOL
    ):
        raise ValueError("Frozen manifest does not match the early-warning feature or evaluation contract")
    if (set(manifest["models"]) != set(MODEL_SIZES)
            or manifest["candidate"] not in MODEL_SIZES
            or set(manifest["policies"]) != {"rule", *MODEL_SIZES}
            or set(manifest["input_sha256"]) != set(TRAINING_FILES)):
        raise ValueError("Unexpected frozen model, policy, or input set")
    for name, size in MODEL_SIZES.items():
        model = manifest["models"][name]
        for field in ("mean", "scale", "coefficients", "intercept"):
            values = np.asarray(model[field], dtype=np.float64)
            expected_shape = () if field == "intercept" else (size,)
            if values.shape != expected_shape or not np.isfinite(values).all():
                raise ValueError(f"Invalid manifest field {name}.{field}")
        if any(scale <= 0 for scale in model["scale"]):
            raise ValueError(f"Nonpositive scaler in {name}")
    for policy in manifest["policies"].values():
        threshold = policy["threshold"]
        if policy["disabled"] != (threshold is None) or (threshold is not None and not np.isfinite(threshold)):
            raise ValueError("Invalid frozen alert threshold")
    return manifest


def evaluate(artifacts):
    artifacts = Path(artifacts)
    out = artifacts / "early-warning"
    manifest = load_frozen(artifacts)
    manifest_hash = _hash(out / "manifest.json")
    for name, digest in manifest["input_sha256"].items():
        if _hash(artifacts / name) != digest:
            raise ValueError(f"Frozen training input changed: {name}")
    features, labels, rows = _matrix(artifacts, "test", keep_keys=True)
    _require_two_classes(labels, "retrospective test")
    episodes = _episode_keys(artifacts, "test")
    variants = {}
    trace_file = out / "warnings.test.jsonl"
    pending_trace = trace_file.with_suffix(".tmp")
    with pending_trace.open("w", encoding="utf-8") as trace:
        for name, scores in score_features(features, manifest["models"]).items():
            threshold = manifest["policies"][name]["threshold"]
            result = evaluate_warnings(rows, scores, threshold, episodes)
            for warning in result.pop("trace"):
                trace.write(json.dumps({"variant": name, **warning}, allow_nan=False) + "\n")
            result["average_precision"] = float(average_precision_score(labels, scores))
            variants[name] = result
    if _hash(out / "manifest.json") != manifest_hash:
        raise ValueError("Frozen manifest changed during retrospective evaluation")
    pending_trace.replace(trace_file)
    selected = manifest["candidate"]
    candidate, rule = variants[selected], variants["rule"]
    replicate = (candidate["actionable"] > rule["actionable"] and candidate["within_budget"]
                 and candidate["non_actionable"] <= rule["non_actionable"])
    report = {
        "status": "retrospective_comparison", "target": TARGET, "manifest_sha256": manifest_hash,
        "test_input_sha256": {name: _hash(artifacts / name) for name in
                              ("decisions.test.jsonl", "episodes.test.jsonl")},
        "candidate": selected, "decision": "independent_replication" if replicate else "keep_rule",
        "decisions": len(rows), "positive_decisions": int(labels.sum()), "variants": variants,
        "paired_candidate_vs_rule": paired_recall_interval(candidate, rule),
        "warning_trace": trace_file.name, "warning_trace_sha256": _hash(trace_file),
    }
    write_json(out / "results.json", report)
    return report


def replay(artifacts, scenario_path):
    """Yield fresh scores from the demo's ordered log slice, without ground truth."""
    from logml_demo.scenario import iter_logs, load_scenario

    manifest = load_frozen(artifacts)
    scenario = load_scenario(scenario_path)
    start, end = scenario["visible_start_epoch"], scenario["visible_end_epoch_exclusive"]
    if start % STEP or end % STEP or start >= end or scenario["warmup_start_epoch"] > start - WINDOW:
        raise ValueError("Replay requires aligned bounds, a nonempty clip, and full warm-up")
    logs = [(event["ts"], event["level"], event["component"], event["message"])
            for event in iter_logs(artifacts, scenario_path)]
    # Like Kafka replay, score the closing tick using logs strictly before it.
    rows = list(iter_feature_rows(logs, range(start, end + STEP, STEP)))
    if not rows:
        return
    scores = score_features([features for _, features in rows], manifest["models"])
    thresholds = {name: policy["threshold"] for name, policy in manifest["policies"].items()}
    for index, (tick, _) in enumerate(rows):
        values = {name: float(series[index]) for name, series in scores.items()}
        yield {"target": TARGET, "location": scenario["location"], "timestamp": tick,
               "scores": values, "above_threshold": {
                   name: threshold is not None and values[name] >= threshold
                   for name, threshold in thresholds.items()
               }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("train", "evaluate", "replay"):
        command = commands.add_parser(name)
        command.add_argument("--artifacts", type=Path, default=Path("artifacts/logml"))
        if name == "replay":
            command.add_argument("--scenario", type=Path, default=Path("artifacts/demo/scenario.json"))
    args = parser.parse_args()
    try:
        if args.command == "train":
            manifest = train(args.artifacts)
            print(json.dumps({key: manifest[key] for key in
                              ("status", "candidate", "training_decisions", "validation_decisions")}))
        elif args.command == "evaluate":
            report = evaluate(args.artifacts)
            print(json.dumps({key: report[key] for key in ("status", "decision", "candidate", "decisions")}))
        else:
            scored = 0
            for row in replay(args.artifacts, args.scenario):
                print(json.dumps(row, allow_nan=False))
                scored += 1
            print(f"Replay completed: {scored} nonempty decisions", file=sys.stderr)
    except (OSError, ValueError, KeyError, ConvergenceWarning) as exc:
        parser.exit(1, f"Early-warning experiment: {exc}\n")


if __name__ == "__main__":
    main()
