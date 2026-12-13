"""Short-term FIFO pressure projection. Independent of the frozen long model."""

from collections import deque
from math import isfinite
from statistics import median

from ops75.observations import STEP, visibility

SHORT = ("near", "imminent")
COOLDOWN = 300


def band(lead):
    """At publication, a given future onset belongs to at most one scoring band."""
    if 0 < lead <= 60:
        return "imminent"
    if 60 < lead <= 180:
        return "near"
    if 300 <= lead <= 600:
        return "early"
    return None


def project(history):
    """Estimate when more than 5% of the last five minutes of deadlines will be missed.

    For one FIFO the time frontier of unfinished work moves with the age of the head.
    Crossing 120 s alone is insufficient: another 5% of the matured arrival window
    must fall behind. Convert that count to seconds at the measured arrival rate.
    """
    if len(history) < 84:
        return None
    recent = history[-12:]
    state, valid = visibility(recent, "worker")
    if state == "unknown":
        return None
    current = valid[-1]
    if not all(isfinite(v) and v >= 0 for r in valid for v in
               (r.age, r.depth, r.arrivals, r.completions)):
        return None
    if current.age < 5 or current.depth < 2:
        return {"eta_s": None, "reason": "low_pressure"}
    due = [r.arrivals for r in history[-84:-24] if r.worker]
    if len(due) < 36 or sum(due) < 20:
        return None
    arrivals = sum(r.arrivals for r in valid)/(len(valid)*STEP)
    throughput = sum(r.completions for r in valid)/(len(valid)*STEP)
    if arrivals <= throughput or current.depth <= valid[0].depth:
        return {"eta_s": None, "reason": "not_growing"}
    slopes = [(current.age-r.age)/(current.end-r.end) for r in valid if current.end-r.end>=20]
    if not slopes:
        return None
    age_slope = median(slopes)
    if age_slope <= 0:
        return {"eta_s": None, "reason": "not_growing"}
    slope = min(1., (age_slope + (arrivals-throughput)/arrivals)/2)
    overdue_span = .05*sum(due)*60/len(due)/arrivals
    eta = (120 + overdue_span - current.age)/slope - (history[-1].end-current.end)
    return dict(eta_s=max(0.,eta), age_s=current.age, slope=slope, depth=current.depth,
                arrivals_s=arrivals, completions_s=throughput, reason="projected_pressure")


class ShortWarnings:
    def __init__(self):
        self.history = deque(maxlen=84)
        self.previous = self.last_notice = self.clear_since = None
        self.last_by_band = {}
        self.pending = None
        self.open_warning = False

    def step(self, row, delay, published):
        if self.previous is not None and row.end != self.previous+STEP:
            raise ValueError("Expected ordered five-second observations")
        self.previous = row.end
        self.history.append(row)
        answer = dict(published=published, band=None, event=None, forecast=None, usable=False, authority=False)
        if delay["event"] == "recovered":
            self.open_warning = False
        if (not 0 <= published-row.end < STEP or delay["episode"] is not None
                or delay["state"] != "healthy"):
            self.pending = self.clear_since = None
            return dict(answer, reason="expired_or_ineligible")
        estimate = project(list(self.history))
        if estimate is None:
            self.pending = self.clear_since = None
            return dict(answer, reason="insufficient_telemetry")
        answer.update(usable=True, forecast=estimate, reason=estimate["reason"])
        eta = estimate["eta_s"]
        if eta is None:
            self.pending = None
            if self.clear_since is None:
                self.clear_since = row.end
            if row.end-self.clear_since >= 120:
                self.open_warning = False
            return answer
        self.clear_since = None
        remaining = eta-(published-row.end)
        # Avoid threshold-edge oscillation: require a 15 s buffer at the upper
        # edge of the imminent band and 30 s at each end of the near band.
        candidate = "near" if 90 <= remaining <= 150 else "imminent" if 0 < remaining <= 45 else None
        previous,self.pending = self.pending,candidate
        if not candidate or previous != candidate:
            return answer
        if published-self.last_by_band.get(candidate,-COOLDOWN) < COOLDOWN:
            return answer
        self.last_by_band[candidate] = published
        new = not self.open_warning and (self.last_notice is None or published-self.last_notice>=COOLDOWN)
        if new:
            self.last_notice = published
            self.open_warning = True
        answer.update(band=candidate,event="warning" if new else "urgency_update")
        return answer
