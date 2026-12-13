"""Online estimates from available telemetry only. Unknown is not recovery."""

from dataclasses import dataclass

from .windows import percentile

FAMILIES = ("checkout_errors", "checkout_latency", "fulfilment_delay")


def indicators(tick, windows):
    fast = windows[60]
    approved = fast["quality"].get("gateway") == "ready"
    calls = [d for _,s,d in fast["business"] if s=="gateway" and d["stage"]=="checkout" and d["result"]!="declined"]
    success = [d["elapsed_ms"] for d in calls if d["result"]=="ok"]
    accepted, completed = {}, {}
    for at,service,item in windows[900]["business"]:
        if service=="fulfilment":
            target = accepted if item["stage"]=="accepted" else completed
            target.setdefault(item["transaction_ref"],at)
    late = [completed.get(key,float("inf")) > at+120 for key,at in accepted.items()
            if tick-300 <= at+120 < tick]
    return {
        "checkout_errors": (sum(d["result"]!="ok" for d in calls)/len(calls) if approved and len(calls)>=50 else None,
                            len(calls)),
        "checkout_latency": (percentile(success) if approved and len(success)>=50 else None,len(success)),
        "fulfilment_delay": (sum(late)/len(late) if windows[900]["quality"].get("fulfilment")=="ready"
                             and len(late)>=20 else None,len(late)),
    }


@dataclass
class Condition:
    onset: int | None = None
    confirmed: int | None = None
    healthy_since: int | None = None
    previous: int | None = None

    def update(self, family, tick, value, count):
        if self.previous is not None:
            if tick <= self.previous:
                raise ValueError("Decision already published")
            if tick-self.previous != 5:
                self.healthy_since = None
                if self.confirmed is None:
                    self.onset = None
        self.previous = tick
        limit = {"checkout_errors":.02,"checkout_latency":1000,"fulfilment_delay":.05}[family]
        if value is None:
            self.healthy_since = None
            if self.confirmed is None:
                self.onset = None
            state = "unknown"
        elif value>limit:
            self.healthy_since = None
            if self.onset is None:
                self.onset = tick
            if self.confirmed is None and tick-self.onset >= (60 if family=="fulfilment_delay" else 30):
                self.confirmed = tick
            state = "confirmed" if self.confirmed is not None else "degraded"
        elif self.confirmed is not None:
            if self.healthy_since is None:
                self.healthy_since = tick
            state = "recovering" if tick-self.healthy_since<120 else "recovered"
        else:
            self.onset = None
            state = "healthy"
        result = dict(family=family,tick=tick,value=value,count=count,state=state,
                      onset=self.onset,confirmed=self.confirmed)
        if state == "recovered":
            self.onset = self.confirmed = self.healthy_since = None
        return result


def detect(states, tick, windows):
    values = indicators(tick, windows)
    return [states.setdefault(name,Condition()).update(name,tick,*values[name]) for name in FAMILIES]
