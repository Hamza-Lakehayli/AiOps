"""Read-only incident routing. Every instance owns exactly one scoped journey."""

from collections import deque
from dataclasses import dataclass
from math import ceil

from ops7.rules import Condition, FAMILIES
from ops75.observations import STEP, quality

LIMITS = dict(checkout_errors=.02, checkout_latency=1000, fulfilment_delay=.05)
INCREASE = dict(checkout_errors=.05, checkout_latency=500, fulfilment_delay=.15)


@dataclass
class Route:
    family: str
    first: int | None = None
    initial_value: float | None = None
    worsening: int | None = None
    escalated: bool = False
    acknowledged: bool = False
    advisory: bool = False
    blind: bool = False
    previous: int | None = None

    def acknowledge(self, episode):
        if self.first is None or episode != self.first:
            raise ValueError("No matching open episode")
        self.acknowledged = True

    def update(self, tick, state, value):
        if self.previous is not None and tick <= self.previous:
            raise ValueError("Duplicate or out-of-order decision")
        if self.previous != tick-STEP:
            self.worsening = None
        self.previous = tick
        if state == "unknown":
            self.worsening = None
            event = None if self.blind else "visibility_lost"
            self.blind = True
            return event
        self.blind = False
        if state == "recovered":
            self.first = self.initial_value = self.worsening = None
            self.escalated = self.acknowledged = self.advisory = False
            return "recovered"
        if state != "confirmed":
            self.worsening = None
            if state == "healthy":
                self.advisory = False
            elif state == "degraded" and not self.advisory and self.first is None:
                self.advisory = True
                return "advisory"
            return None
        if self.first is None:
            self.first, self.initial_value = tick, value
            return "initial"
        if self.acknowledged or self.escalated or tick-self.first < 900:
            return None
        if value < self.initial_value + INCREASE[self.family]:
            self.worsening = None
        elif self.worsening is None:
            self.worsening = tick
        elif tick-self.worsening >= 60:
            self.escalated = True
            return "escalation"
        return None


class Alerts:
    def __init__(self, scope="pilot/lab/checkout"):
        self.scope = scope
        self.conditions = {name:Condition() for name in FAMILIES}
        self.routes = {name:Route(name) for name in FAMILIES}
        self.rows = deque(maxlen=180)
        self.worker_count = 0
        self.latest = None
        self.late = deque()
        self.partial_since = {}

    def _checkout(self, rows, t):
        recent = [r for r in rows[-12:] if r.calls is not None]
        age = t-recent[-1].end+STEP if recent else None
        status = quality(len(recent),12,age) if len(rows)>=12 else "unknown"
        durations = []
        errors = error_bins = slow_bins = 0
        for row in recent:
            failed = slow = False
            for code,ms in row.calls:
                if 200 <= code < 300:
                    durations.append(ms)
                    slow |= ms>1000
                elif code >= 500:
                    errors += 1
                    failed = True
            error_bins += failed
            slow_bins += slow
        n = len(durations)
        total = n+errors
        latency = sorted(durations)[ceil(.95*n)-1] if n else None
        for family,count,value,affected in (
            ("checkout_errors",total,errors/total if total else None,error_bins),
            ("checkout_latency",n,latency,slow_bins),
        ):
            valid = count>=50 if status=="full" else count>=30 and count*12>=50*len(recent)
            if not valid or status=="unknown":
                value = None
            # Uncertain positive estimates remain visible as advisories. They cannot
            # start a confirmation or a recovery streak without corroboration.
            advisory = False
            if status=="partial" and value is not None and value>LIMITS[family]:
                if affected<2:
                    self.partial_since.pop(family,None)
                    advisory = True
                else:
                    advisory = t-self.partial_since.setdefault(family,t)<10
            else:
                self.partial_since.pop(family,None)
            yield family, value, count, status, advisory

    def _delay(self, rows, t):
        latest = self.latest
        age = t-latest.end+STEP if latest else None
        visibility = quality(self.worker_count,180,age) if len(rows)==180 else "unknown"
        if visibility=="unknown":
            return None,0,visibility
        due_rows = rows[-84:-24]
        seen = [r for r in due_rows if r.worker]
        due = sum(r.arrivals for r in seen)
        if len(seen)<36 or due<20:
            return None,due,visibility
        # In a single FIFO, all arrivals after the head are still pending.
        # Subtract the most recent 120 s only when all bins are witnessed.
        # Otherwise count fully witnessed bins plus the head itself if observed.
        cutoff = latest.end-latest.age
        pending = 0
        if latest.depth and cutoff<t-120:
            if len(seen)==60 and latest.end==t and all(r.worker for r in rows[-24:]):
                pending = min(due,max(0,latest.depth-sum(r.arrivals for r in rows[-24:])))
            else:
                for r in seen:
                    if r.end-STEP>=cutoff:
                        pending += r.arrivals
                    elif cutoff<r.end and r.arrivals:
                        pending += 1
        late = sum(t-420<=at<t-120 for at in self.late)
        if late+pending > due:
            return None,due,visibility
        return (late+pending)/due,due,visibility

    def update(self,row):
        t = row.end
        if self.rows and self.rows[-1].end+STEP!=t:
            raise ValueError("Supply ordered, explicit five-second bins")
        if len(self.rows)==180:
            self.worker_count -= self.rows[0].worker
        self.rows.append(row)
        if row.worker:
            self.worker_count += 1
            self.latest = row
            self.late.extend(done-elapsed for done,elapsed in row.finished if elapsed>120)
        while self.late and self.late[0]<t-420:
            self.late.popleft()
        rows = list(self.rows)
        measures = list(self._checkout(rows,t))
        measures.append(("fulfilment_delay",*self._delay(rows,t),False))
        output = {}
        for name,value,count,vis,advisory in measures:
            route = self.routes[name]
            d = self.conditions[name].update(name,t,None if advisory else value,count)
            if advisory:
                d.update(state="degraded",value=value)
            event = route.update(t,d["state"],value)
            output[name] = dict(**d,visibility=vis,event=event,episode=route.first,
                                page=event in ("initial","escalation"),authority=False)
        return output
