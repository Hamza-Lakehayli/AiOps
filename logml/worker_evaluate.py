"""Freeze an operator policy and evaluate warnings against independent stalls."""

from bisect import bisect_left
from statistics import median

import numpy as np
from sklearn.metrics import average_precision_score, precision_recall_curve

from .worker_features import HORIZON, MIN_LEAD, STEP
from .worker_models import METHODS, RULE_THRESHOLDS
from .worker_truth import CONFIRMATION_SECONDS

COOLDOWN = 300
OPERATOR_BUDGET = 1.0
QUANTILES = (0.50, 0.75, 0.90, 0.95, 0.99)
CATEGORIES = ("useful", "late", "repeated", "without_episode", "censored")


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def decisions(rows, method, threshold):
    last = None
    for row in rows:
        score = row["scores"][method]
        crosses = False
        if threshold is not None and score is not None:
            crosses = row["scores"]["rule_eligible"] and score > threshold if method == "rule" else score >= threshold
        if not crosses:
            yield "observe"
        elif last is not None and row["tick"] - last < COOLDOWN:
            yield "cooldown"
        else:
            last = row["tick"]
            yield "notify"


def per_run(rows, reference, method, threshold):
    onsets = [episode["onset"] for episode in reference["episodes"]]
    ticks = [row["tick"] for row in rows if row["features"] is not None]
    covered = sum(any(onset - HORIZON <= tick <= onset - MIN_LEAD for tick in ticks) for onset in onsets)
    until = reference["observed_until"]
    scored = sum(min(STEP, max(0, until - row["tick"])) for row in rows if row["scores"][method] is not None)
    counts = dict.fromkeys(CATEGORIES, 0)
    matches = set()
    leads = []
    for row, decision in zip(rows, decisions(rows, method, threshold), strict=True):
        if decision != "notify":
            continue
        tick = row["tick"]
        index = bisect_left(onsets, tick)
        if index < len(onsets) and onsets[index] <= tick + HORIZON:
            lead = onsets[index] - tick
            if index in matches:
                counts["repeated"] += 1
            elif lead < MIN_LEAD:
                counts["late"] += 1
            else:
                counts["useful"] += 1
                matches.add(index)
                leads.append(lead)
        elif tick + HORIZON + CONFIRMATION_SECONDS > until:
            counts["censored"] += 1
        else:
            counts["without_episode"] += 1
    return dict(episodes=len(onsets), covered=covered, leads=leads, counts=counts,
                observed_seconds=until - reference["observed_from"], scored_seconds=scored)


def summarize(results):
    episodes = sum(run["episodes"] for run in results)
    covered = sum(run["covered"] for run in results)
    leads = [lead for run in results for lead in run["leads"]]
    counts = {key: sum(run["counts"][key] for run in results) for key in CATEGORIES}
    non_useful = sum(counts[key] for key in ("late", "repeated", "without_episode"))
    hours = sum(run["observed_seconds"] for run in results) / 3600
    return dict(episodes=episodes, covered=covered, anticipated=len(leads), coverage=ratio(covered, episodes),
                useful_recall_all=ratio(len(leads), episodes), useful_recall_covered=ratio(len(leads), covered),
                observed_hours=hours, scored_hours=sum(run["scored_seconds"] for run in results) / 3600,
                counts=counts, total_notifications=sum(counts.values()), non_useful_per_24h=ratio(non_useful * 24, hours),
                median_lead_s=median(leads) if leads else None)


def evaluate(group, method, threshold):
    return summarize([per_run(rows, truth, method, threshold) for rows, truth in group])


def passes(metrics):
    rate = metrics["non_useful_per_24h"]
    return metrics["anticipated"] > 0 and rate is not None and rate <= OPERATOR_BUDGET


def select_policy(group):
    selected = {}
    candidates = {}
    for method in METHODS:
        margins = [row["scores"][method] for rows, _ in group for row in rows if row["scores"][method] is not None]
        thresholds = RULE_THRESHOLDS if method == "rule" else sorted(set(np.quantile(margins, QUANTILES))) if margins else []
        attempts = [dict(threshold=float(threshold), metrics=evaluate(group, method, threshold)) for threshold in thresholds]
        candidates[method] = attempts
        within_budget = [trial for trial in attempts if trial["metrics"]["non_useful_per_24h"] is not None and
                         trial["metrics"]["non_useful_per_24h"] <= OPERATOR_BUDGET]
        selected[method] = min(within_budget, key=lambda trial: (-trial["metrics"]["anticipated"],
                               trial["metrics"]["total_notifications"], -trial["threshold"]), default=None)
    eligible = [method for method in METHODS if selected[method] and passes(selected[method]["metrics"])]
    winner = min(eligible, key=lambda method: (-selected[method]["metrics"]["anticipated"],
                 selected[method]["metrics"]["total_notifications"], METHODS.index(method)), default="observe_only")
    return dict(selected=selected, candidates=candidates, candidate=winner, budget_per_24h=OPERATOR_BUDGET,
                cooldown_seconds=COOLDOWN)


def score_quality(group, method, train_rate):
    rows = [row for runs, _ in group for row in runs if row["label"] is not None and row["scores"][method] is not None]
    labels = [row["label"] for row in rows]
    output = dict(scored_labeled_ticks=len(rows), positive_ticks=sum(labels), average_precision=None,
                  precision_recall=None, brier=None, baseline_brier=None, probability_bins=[],
                  probability_display_allowed=False)
    if len(set(labels)) == 2:
        raw = [row["scores"][method] for row in rows]
        precision, recall, thresholds = precision_recall_curve(labels, raw)
        output.update(average_precision=float(average_precision_score(labels, raw)),
                      precision_recall=dict(precision=precision.tolist(), recall=recall.tolist(),
                                            thresholds=thresholds.tolist()))
    paired = [(row["label"], row["scores"]["probabilities"][method]) for row in rows
              if row["scores"]["probabilities"][method] is not None]
    if not paired or train_rate is None:
        return output
    truth, probabilities = np.asarray(paired).T
    brier = float(np.mean((truth - probabilities) ** 2))
    baseline = float(np.mean((truth - train_rate) ** 2))
    bin_ids = np.minimum((probabilities * 10).astype(int), 9)
    output.update(brier=brier, baseline_brier=baseline, probability_display_allowed=brier < baseline,
                  probability_bins=[dict(low=i / 10, high=(i + 1) / 10, ticks=int(mask.sum()),
                                         observed_rate=float(truth[mask].mean()) if mask.any() else None,
                                         mean_probability=float(probabilities[mask].mean()) if mask.any() else None)
                                    for i in range(10) for mask in (bin_ids == i,)])
    return output


def paired_bootstrap(group, method, threshold, rule_threshold, *, draws=1000):
    differences = []
    for rows, truth in group:
        trial = per_run(rows, truth, method, threshold)
        rule = per_run(rows, truth, "rule", rule_threshold)
        differences.append((trial["episodes"], trial["counts"]["useful"] - rule["counts"]["useful"]))
    samples = []
    if differences:
        values = np.asarray(differences)
        rng = np.random.default_rng(42)
        for _ in range(draws):
            episodes, gain = values[rng.integers(len(values), size=len(values))].sum(axis=0)
            if episodes:
                samples.append(gain / episodes)
    return dict(seed=42, unit="run", draws=draws, excluded=draws - len(samples),
                interval_95=np.quantile(samples, [0.025, 0.975]).tolist() if samples else None)


def publication_verdict(candidate, test_metrics, gain):
    if candidate in METHODS[1:] and passes(test_metrics[candidate]) and gain and gain["interval_95"]:
        if gain["interval_95"][0] > 0:
            return candidate
    if candidate != "observe_only" and passes(test_metrics["rule"]):
        return "rule"
    return "observe_only"
