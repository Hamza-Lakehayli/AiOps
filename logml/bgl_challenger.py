"""Train the V6 development-only BGL ablation; the live models are never replaced."""

import argparse
import pickle
from bisect import bisect_left
from itertools import groupby
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score
from threadpoolctl import threadpool_limits

from .bgl_signal import DEV, development_inputs
from .early_warning import load_frozen, score_logistic
from .early_warning_data import FEATURE_NAMES, iter_labelled_rows, load_episodes
from .early_warning_metrics import WarningPolicy
from .embeddings import normalize_message
from .v6_evidence import digest, publish, read, sources, verify, write
from .warning_quality import open_events
from .windows import LEVELS, included

ROOT = Path("artifacts/logml")
EXTRA = ("severity_60s", "severity_5_to_10m", "severity_age_s", "no_severity", "distinct_text_30m")
FEATURES = FEATURE_NAMES + EXTRA
SIZES = {"base": len(FEATURE_NAMES), "extended": len(FEATURES)}
PARAMS = dict(max_depth=3, max_iter=100, learning_rate=0.05, early_stopping=False, random_state=42)


def enrich(events, rows):
    """Join sorted, label-blind feature rows using only [tick-1800, tick)."""
    times = [event[0] for event in events]
    severity = [ts for ts, level, *_ in events if level in LEVELS]
    texts = [(component, normalize_message(component, message)) for _, _, component, message in events]
    for tick, base in rows:
        left, right = bisect_left(times, tick - 1800), bisect_left(times, tick)
        end = bisect_left(severity, tick)
        missing = not end or severity[end - 1] < tick - 1800
        yield [*base, end - bisect_left(severity, tick - 60),
               bisect_left(severity, tick - 300) - bisect_left(severity, tick - 600),
               0 if missing else tick - severity[end - 1], int(missing), len(set(texts[left:right]))]


def matrix(root, split):
    if split not in DEV:
        raise ValueError("Only train and validation are permitted")
    config = read(root / "splits.json")
    if config["cohort_percent"] != 5:
        raise ValueError("Development cohort must be the original five percent")
    low, high = config["bounds"][split]
    n = config["counts"][split]["windows"]
    features = np.empty((n, len(FEATURES)), dtype=np.float32)
    labels = np.empty(n, dtype=bool)
    keys, size = [], 0
    with open_events(root) as db:
        for loc, items in groupby(iter_labelled_rows(root, split), key=lambda row: row[0]):
            if not included(loc, 5):
                raise ValueError("Undeclared training location")
            events = db.execute("SELECT ts,level,component,message FROM events WHERE location=? AND ts>=? "
                                "AND ts<? ORDER BY ts,event_id", (loc, low, high)).fetchall()
            rows = list(items)
            extra = enrich(events, ((t, x) for _, t, x, _ in rows))
            for (_, tick, _, onset), values in zip(rows, extra, strict=True):
                features[size] = values
                labels[size] = onset is not None and 60 <= onset - tick < 600
                if split == "validation":
                    keys.append((loc, tick, onset))
                size += 1
    if len(np.unique(labels[:size])) != 2:
        raise ValueError("Insufficient development classes")
    return features[:size], labels[:size], keys


def prediction_scores(features, models, frozen):
    return dict(rule=features[:, 1:6].sum(axis=1),
                recent=score_logistic(features[:, :15].astype(np.float64), frozen["models"]["recent"]),
                **{name: model.predict_proba(features[:, :SIZES[name]])[:, 1] for name, model in models.items()})


def select(policy, max_non_useful):
    thresholds = np.unique(policy.scores)
    if len(thresholds) > 51:
        thresholds = np.unique(np.quantile(policy.scores, np.linspace(0, 1, 51), method="nearest"))
    enabled = [policy.run(float(value), trace=False) for value in thresholds]
    candidates = [r for r in enabled if r["within_budget"] and r["non_actionable"] <= max_non_useful and r["actionable"]]
    return min(candidates, key=lambda r: (-r["actionable"], r["warnings"], -r["threshold"]),
               default=policy.run(None, trace=False))


def inputs(root):
    return dict(files=development_inputs(root), code=sources("bgl_challenger", "bgl_signal", "early_warning",
                "early_warning_data", "early_warning_metrics", "windows", "embeddings"),
                sklearn=sklearn.__version__, numpy=np.__version__, params=PARAMS, features=list(FEATURES))


def load_models(folder, root=ROOT):
    verify(folder, inputs(root))
    manifest = read(folder / "report.json")
    models = {}
    for name in SIZES:
        path = folder / f"{name}.pkl"
        if digest(path) != manifest["hashes"][name]:
            raise ValueError("Unrecognized local model")
        models[name] = pickle.loads(path.read_bytes())
        probe = manifest["probe"]
        scores = models[name].predict_proba(np.asarray(probe["features"])[:, :SIZES[name]])[:, 1]
        if not np.allclose(scores, probe[name], atol=1e-6, rtol=0):
            raise ValueError("BGL model reload parity failed")
    return models


def fit(folder, root=ROOT):
    def build(stage):
        frozen = load_frozen(root)
        train, y, _ = matrix(root, "train")
        print(f"Fitting on {len(y)} windows", flush=True)
        models, hashes = {}, {}
        for name, width in SIZES.items():
            models[name] = HistGradientBoostingClassifier(**PARAMS).fit(train[:, :width], y)
            path = stage / f"{name}.pkl"
            path.write_bytes(pickle.dumps(models[name], protocol=5))
            hashes[name] = digest(path)
        train_stats = dict(rows=len(y), positive=int(y.sum()))
        del train, y
        x, y, keys = matrix(root, "validation")
        episodes = [(loc, start) for loc, start, _ in load_episodes(root, "validation")]
        margins = prediction_scores(x, models, frozen)
        reports = {}
        for name, scores in margins.items():
            p = WarningPolicy(keys, scores, episodes)
            if name in SIZES:
                result = select(p, reports["rule"]["non_actionable"])
            else:
                threshold = 2 if name == "rule" else frozen["policies"][name]["threshold"]
                result = p.run(threshold, trace=False)
            reports[name] = dict(**result, ap_useful=float(average_precision_score(y, scores)),
                                 ap_10m=float(average_precision_score([k[2] is not None for k in keys], scores)))
        challenger = min(SIZES, key=lambda n: (-reports[n]["actionable"], reports[n]["warnings"], SIZES[n]))
        candidate = challenger if reports[challenger]["threshold"] is not None else "rule"
        policy = dict(candidate=candidate, diagnostic_challenger=challenger,
                      thresholds={key: value["threshold"] for key, value in reports.items()})
        write(stage / "policy.json", policy)
        return dict(policy=policy, validation=reports, train=train_stats, validation_rows=len(y), hashes=hashes,
                    policy_sha256=digest(stage / "policy.json"), probe=dict(features=x[:20].tolist(),
                        **{name: margins[name][:20].tolist() for name in SIZES}))

    with threadpool_limits(limits=2):
        report = publish(folder, inputs(root), build)
        load_models(folder, root)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["fit"])
    parser.add_argument("--out", type=Path, required=True)
    print(fit(parser.parse_args().out)["policy"])
