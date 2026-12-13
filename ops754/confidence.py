"""Confidence routing for the read-only FIFO shadow. No incident or action clients."""

from collections import deque

from ops752.forecast import COOLDOWN
from ops753.forecast import cell
from ops753.shadow import Recheck


class Corroborated(Recheck):
    """Bridge a short gateway delivery hole only with adequate recent measured volume."""
    def _checkout(self, rows, t):
        observed = [b for b in rows[-12:] if b.calls is not None]
        if len(rows) < 12 or len(observed) < 7 or t-observed[-1].end > 10:
            yield from super()._checkout(rows, t)
            return
        # The original path still owns the good windows and the 30 s persistence.
        for name, value, count, status, advisory in super()._checkout(rows, t):
            if status == "unknown" and count >= 30 and count*12 >= 50*len(observed):
                calls = [call for row in observed for call in row.calls]
                if name == "checkout_errors":
                    value = sum(code >= 500 for code, _ in calls)/count
                    affected = sum(any(c >= 500 for c, _ in b.calls) for b in observed)
                    high = value > .02
                else:
                    durations = sorted(ms for code, ms in calls if 200 <= code < 300)
                    value = durations[(95*count-1)//100]
                    affected = sum(any(200 <= c < 300 and ms > 1000 for c, ms in b.calls) for b in observed)
                    high = value > 1000
                # Missing samples cannot justify recovery. Only bridge a sustained breach.
                if high and affected >= 3 and self.conditions[name].onset is not None:
                    status, advisory = "corroborated", False
                else:
                    value = None
            yield name, value, count, status, advisory


def bucket(estimate, history):
    """Coarse strata keep support across different absolute traffic levels."""
    recent = [r for r in history if r.worker]
    growth = (recent[-1].depth-recent[0].depth)/max(5, recent[-1].end-recent[0].end)
    return ":".join(map(str, (int(estimate["arrivals_s"] >= 1.7),
                             int(estimate["completions_s"] >= .8),
                             int(estimate["slope"] >= .46),
                             int(growth > .4), min(6, int(estimate["age_s"]//20)))))


class Confidence:
    """Turn uncertain pressure into a watch. An imminent alarm can stand alone."""
    def __init__(self, model, eta):
        self.model, self.eta = model, eta
        self.history = deque(maxlen=12)
        self.pending = self.active = self.clear_since = None
        self.last = -COOLDOWN
        self.updated = False

    def step(self, row, delay, raw, published):
        if self.history and row.end != self.history[-1].end+5:
            raise ValueError("Explicit five-second observations required")
        self.history.append(row)
        result = dict(published=published, usable=False, level="unknown", event=None, band=None,
                      clear_rate=None, support=0, eta_s=None, learned_eta_s=None, authority=False)
        if delay["event"] == "recovered":
            self.active = None
        if not 0 <= published-row.end < 5 or delay["state"] == "unknown" or not row.worker:
            self.pending = self.clear_since = None
            return result
        if delay["episode"] is not None or not raw["usable"]:
            self.pending = self.clear_since = None
            if delay["episode"] is not None:
                result["level"] = "confirmed"
            elif delay["state"] == "degraded":
                result["level"] = "watch"
            return result
        result["usable"] = True
        estimate = raw["forecast"]
        if estimate["eta_s"] is None:
            self.pending = None
            self.clear_since = self.clear_since or row.end
            if row.end-self.clear_since >= 120:
                self.active = None
            result["level"] = "healthy"
            return result
        self.clear_since = None
        group = self.model.get(bucket(estimate, self.history))
        lag = published-row.end
        eta = max(0, estimate["eta_s"]-lag)
        learned = self.eta.get(cell(estimate))
        empirical = max(0, learned["eta_s"]-lag) if learned else None
        risk = group["clear_rate"] if group else None
        result.update(level="watch", eta_s=eta, learned_eta_s=empirical, clear_rate=risk,
                      support=group["n"] if group else 0)
        agrees = empirical is not None and 60 < empirical <= 180 and abs(empirical-eta) <= 45
        strong = risk is not None and risk <= (.20 if agrees else .08)
        candidate = None
        if 90 <= eta <= 150 and strong:
            candidate = "near"
        elif 0 < eta <= 45:
            candidate = "imminent"
        previous, self.pending = self.pending, candidate
        if self.active and published-self.last > 180:
            self.active = None
        if candidate and candidate == previous:
            if published-self.last >= COOLDOWN:
                self.last, self.active, self.updated = published, candidate, False
                result.update(event="warning", band=candidate)
            elif self.active == "near" and candidate == "imminent" and not self.updated:
                self.active, self.updated = candidate, True
                result.update(event="urgency_update", band=candidate)
        if self.active:
            result["level"] = "critical" if self.active == "imminent" else "warning"
        return result
