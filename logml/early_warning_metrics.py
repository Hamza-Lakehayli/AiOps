"""Validation-frozen warning policy and paired location-level uncertainty."""

from collections import Counter

import numpy as np

from .early_warning_data import MIN_LEAD
from .windows import HORIZON

COOLDOWN = 300
BUDGET = 1
QUANTILES = 51


class WarningPolicy:
    """Prepared evaluation data; keys are (location, tick, next onset or None)."""

    def __init__(self, rows, scores, episodes):
        self.rows = rows
        self.scores = np.asarray(scores, dtype=np.float64)
        if self.scores.shape != (len(rows),) or not np.isfinite(self.scores).all():
            raise ValueError("Warning policy needs one finite score per decision")
        self.totals = Counter(location for location, _ in episodes)
        self.covered = Counter(location for location, _ in {
            (location, onset) for location, tick, onset in rows
            if onset is not None and MIN_LEAD <= onset - tick < HORIZON
        })
        self.days = Counter(location for location, _ in {
            (location, tick // 86400) for location, tick, _ in rows
        })
        self.monitored_days = self.days.total()

    def run(self, threshold, *, trace=True, cooldown=COOLDOWN, latest_severity=None, scope=None):
        warned_at, matched = {}, set()
        counts = Counter()
        per_location = Counter()
        leads, warnings = [], []
        indices = () if threshold is None else np.flatnonzero(self.scores >= threshold)
        for index in indices:
            location, tick, onset = self.rows[index]
            warning_key = (location, tick // 86400) if scope == "day" else location
            previous = warned_at.get(warning_key)
            if previous is not None:
                if tick - previous < cooldown:
                    continue
                if latest_severity is not None and latest_severity[index] < previous:
                    continue
            warned_at[warning_key] = tick
            lead = None if onset is None else onset - tick
            key = (location, onset)
            if lead is None or not 0 < lead < HORIZON:
                outcome = "unmatched"
            elif lead < MIN_LEAD:
                outcome = "late"
            elif key in matched:
                outcome = "duplicate"
            else:
                outcome = "actionable"
                matched.add(key)
                leads.append(lead)
            counts[outcome] += 1
            if trace:
                per_location[location, outcome] += 1
                warnings.append({"location": location, "tick": tick, "onset": onset,
                                 "lead_seconds": lead, "score": float(self.scores[index]),
                                 "outcome": outcome})
        actionable = counts["actionable"]
        non_actionable = counts.total() - actionable
        covered, total = self.covered.total(), self.totals.total()
        result = {
            "threshold": threshold, "episodes_total": total, "episodes_covered": covered,
            "coverage_fraction": covered / total if total else None,
            "actionable": actionable, "missed_covered": covered - actionable, "missed_all": total - actionable,
            "recall_covered": actionable / covered if covered else None,
            "recall_all": actionable / total if total else None,
            "late": counts["late"], "duplicate": counts["duplicate"], "unmatched": counts["unmatched"],
            "warnings": counts.total(), "non_actionable": non_actionable,
            "monitored_location_days": self.monitored_days,
            "non_actionable_per_day": non_actionable / self.monitored_days if self.monitored_days else None,
            "within_budget": non_actionable <= BUDGET * self.monitored_days,
            "median_lead_seconds": float(np.median(leads)) if leads else None,
        }
        if trace:
            result.update(trace=warnings, lead_times=leads, by_location={
                location: {"covered": self.covered[location],
                           "total": self.totals[location], "days": self.days[location],
                           **{outcome: per_location[location, outcome]
                              for outcome in ("actionable", "late", "duplicate", "unmatched")}}
                for location in sorted(self.totals.keys() | self.days.keys())
            })
        return result


def evaluate_warnings(rows, scores, threshold, episodes):
    return WarningPolicy(rows, scores, episodes).run(threshold)


def select_threshold(rows, scores, episodes, *, integer_rule=False):
    policy = WarningPolicy(rows, scores, episodes)
    candidates = np.unique(policy.scores)
    if not integer_rule and len(candidates) > QUANTILES:
        candidates = np.unique(np.quantile(policy.scores, np.linspace(0, 1, QUANTILES), method="nearest"))
    winner = policy.run(None, trace=False)
    for threshold in candidates:
        result = policy.run(float(threshold), trace=False)
        # Candidates are ascending; the latest tie wins, except that disabled
        # is conceptually above every numeric threshold.
        new_key = result["actionable"], -result["warnings"], float(threshold)
        old_key = (winner["actionable"], -winner["warnings"],
                   float("inf") if winner["threshold"] is None else winner["threshold"])
        if result["within_budget"] and new_key > old_key:
            winner = result
    return winner


def paired_recall_interval(candidate, rule):
    left = candidate["by_location"]
    right = rule["by_location"]
    if left.keys() != right.keys() or any(left[loc]["covered"] != right[loc]["covered"] for loc in left):
        raise ValueError("Paired bootstrap requires identical location coverage")
    keys = sorted(left)
    covered = np.array([left[loc]["covered"] for loc in keys])
    contributing_locations = int(np.count_nonzero(covered))
    interval = None
    if contributing_locations:
        differences = np.array([left[loc]["actionable"] - right[loc]["actionable"] for loc in keys])
        sample = np.random.default_rng(42).integers(len(keys), size=(1000, len(keys)))
        denominators = covered[sample].sum(axis=1)
        valid = denominators > 0
        interval = np.percentile(differences[sample].sum(axis=1)[valid] / denominators[valid], [2.5, 97.5]).tolist()
    return {"interval_95": interval, "contributing_locations": contributing_locations,
            "exploratory": contributing_locations < 10 or interval is None or interval[0] <= 0 <= interval[1]}
