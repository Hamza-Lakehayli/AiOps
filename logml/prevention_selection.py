"""Freeze admission thresholds and versioned worker detectors using development only."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

import numpy as np
from threadpoolctl import threadpool_limits

from .detection_audit import attribution, ratio
from .prevention_detector import (METHODS, VERSION, fit_models, label, load_models,
                                  save_models, score, snapshots)
from .prevention_sim import make_tape, manifest, run_passive, specs
from .v6_evidence import fingerprint, publish, sources, write
from .worker_models import RULE_THRESHOLDS

BUDGET = 1
QUANTILES = (.90, .95, .975, .99, .995, .999, 1.)
NOOP = dict(method="observe_only", threshold=None, persistence=1)


def fit_inputs():
    return dict(version=VERSION, code=sources("prevention_selection", "prevention_detector", "prevention_sim",
                "detection_audit", "worker_features", "worker_truth", "worker_models", "worker_sim"),
                quantiles=QUANTILES, budget=BUDGET, cooldown=300)


def data(spec, transform=None):
    tape = make_tape(spec)
    state = run_passive(tape)
    truth = state.truth()
    rows = snapshots(transform(state.logs) if transform else state.logs)
    for row in rows:
        row["label"] = label(row["tick"], truth)
    return rows, truth


class Notifications:
    def __init__(self, policy):
        self.policy = policy
        self.last = self.previous = None
        self.consecutive = 0

    def emit(self, row):
        method = self.policy["method"]
        threshold = self.policy["threshold"]
        tick = row["tick"]
        score_value = row["scores"].get(method)
        crosses = (row["data_status"] == "ready" and threshold is not None and
                   score_value is not None and np.isfinite(score_value))
        if crosses:
            crosses = (row["scores"]["rule_eligible"] and score_value > threshold
                       if method == "rule" else score_value >= threshold)
        if self.previous is None or tick != self.previous + 60:
            self.consecutive = 0
        self.consecutive = self.consecutive + 1 if crosses else 0
        self.previous = tick
        if self.consecutive < self.policy["persistence"] or (self.last is not None and tick-self.last < 300):
            return False
        self.last = tick
        return True


def measure(group, policy):
    counts, leads, pairs = Counter(), [], []
    for rows, truth in group:
        notifications = Notifications(policy)
        ready = [r["tick"] for r in rows if r["data_status"] == "ready"]
        emitted = [r["tick"] for r in rows if notifications.emit(r)]
        result = attribution(ready, emitted, truth)
        pairs.append([result["episodes"], len(result["leads"])])
        counts.update(result["counts"])
        for name in ("episodes", "opportunity", "ready_tick"):
            counts[name] += result[name]
        counts["emissions"] += len(emitted)
        counts["seconds"] += truth["observed_until"] - truth["observed_from"]
        counts["ready_seconds"] += sum(60 for t in ready if t < truth["observed_until"])
        counts["abstained_ticks"] += len(rows)-len(ready)
        leads.extend(result["leads"])
    burden = counts["emissions"] - counts["useful"] - counts["censored"]
    return dict(runs=len(group), pairs=pairs, episodes=counts["episodes"], ready_tick=counts["ready_tick"],
                opportunity=counts["opportunity"], useful=counts["useful"], emissions=counts["emissions"],
                counts={k: counts[k] for k in ("ongoing", "late", "repeated", "unmatched", "censored")},
                non_useful=burden, non_useful_per_24h=ratio(burden*86400, counts["seconds"]),
                precision=ratio(len(leads), counts["emissions"]-counts["censored"]),
                recall=ratio(len(leads), counts["episodes"]), recall_opportunity=ratio(len(leads), counts["opportunity"]),
                median_lead_s=median(leads) if leads else None, hours=counts["seconds"]/3600,
                scored_hours=counts["ready_seconds"]/3600, abstained_ticks=counts["abstained_ticks"])


def trial_key(trial):
    p, m = trial["policy"], trial["metrics"]
    return -m["useful"], m["non_useful"], m["emissions"], METHODS.index(p["method"]), -p["threshold"], p["persistence"]


def select(group):
    trials, qualified, diagnostics = {}, {}, {}
    for method in METHODS:
        scores = [r["scores"][method] for rows, _ in group for r in rows if r["scores"][method] is not None]
        thresholds = RULE_THRESHOLDS if method == "rule" else (
            sorted(set(np.quantile(scores, QUANTILES).tolist())) if scores else [])
        attempts = []
        for threshold in thresholds:
            for persistence in ([1] if method == "rule" else [1, 2]):
                # The rule already requires two consecutive positive trend ticks.
                policy = dict(method=method, threshold=threshold, persistence=persistence)
                metrics = measure(group, policy)
                metrics.pop("pairs")
                attempts.append(dict(policy=policy, metrics=metrics))
        successful = [a for a in attempts if a["metrics"]["useful"]]
        admissible = [a for a in successful if a["metrics"]["non_useful_per_24h"] <= BUDGET]
        if admissible:
            qualified[method] = min(admissible, key=trial_key)
        if successful:
            diagnostics[method] = min(successful, key=lambda a: (a["metrics"]["non_useful"], trial_key(a)))
        trials[method] = attempts
    winner = min(qualified.values(), key=trial_key)["policy"] if qualified else NOOP
    noop = measure(group, NOOP)
    noop.pop("pairs")
    return dict(selected=winner, qualified=qualified, diagnostic_only=diagnostics, trials=trials,
                never_alert=noop, disabled={m: "no useful threshold within budget" for m in METHODS if m not in qualified})


def freeze(out):
    def build(stage):
        tapes = manifest()
        write(stage / "tapes.json", tapes)
        dev = {name: [] for name in ("train", "calibration", "policy")}
        for spec in specs():
            if spec.split in dev:
                dev[spec.split].append(data(spec))
        flat = lambda split: [row for rows, _ in dev[split] for row in rows]
        positives = sum(any(r["features"] and r["label"] == 1 for r in rows) for rows, _ in dev["calibration"])
        fitted = fit_models(flat("train"), flat("calibration"), positives)
        metadata = save_models(stage, fitted)
        for rows, _ in dev["policy"]:
            score(rows, fitted)
        policy = select(dev["policy"])
        return dict(policy=policy, policy_hash=fingerprint(policy), models=metadata,
                    development={k: len(v) for k,v in dev.items()}, alerts_allowed=False)

    with threadpool_limits(limits=2):
        report = publish(out, fit_inputs(), build)
        load_models(out)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze"])
    parser.add_argument("--out", type=Path, required=True)
    result = freeze(parser.parse_args().out)
    print(result["development"], result["policy"]["selected"])
