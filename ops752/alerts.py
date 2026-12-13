"""Adaptive routing over the frozen V7.5.1 signal path. No notification transport."""

from dataclasses import dataclass

from ops7.rules import FAMILIES
from ops75.observations import STEP
from ops751.alerts import Alerts

SEVERE = {"checkout_errors": .20, "checkout_latency": 2000, "fulfilment_delay": .50}
MIN_AGE = 900
HOLD = 60


@dataclass
class Escalation:
    episode: int | None = None
    high_since: int | None = None
    severe_seen: bool = False
    acknowledged: bool = False

    def route(self, d):
        """An existing high tier never becomes new merely because a timer elapsed."""
        event, tick = d["event"], d["tick"]
        if event == "recovered":
            self.episode = self.high_since = None
            self.acknowledged = self.severe_seen = False
            return "recovered"
        if event == "initial":
            self.episode = tick
            self.severe_seen = d["value"] >= SEVERE[d["family"]]
            return "initial"
        if self.episode is None or d["state"] != "confirmed":
            self.high_since = None
            return event
        if not self.severe_seen and d["value"] >= SEVERE[d["family"]]:
            if self.high_since is None:
                self.high_since = tick
            if tick-self.high_since >= HOLD:
                self.severe_seen = True
                if not self.acknowledged and self.high_since-self.episode >= MIN_AGE:
                    return "escalation"
                return "severity_update"
        else:
            self.high_since = None
        return "worsening_update" if event == "escalation" else event


class Router:
    """One state machine per scoped journey. Compare both policies on identical evidence."""
    def __init__(self, scope="pilot/lab/checkout"):
        self.source = Alerts(scope)
        self.routes = {name: Escalation() for name in FAMILIES}

    def acknowledge(self, scope, family, episode):
        route = self.routes[family]
        if scope != self.source.scope or episode is None or route.episode != episode:
            raise ValueError("Unknown scoped episode")
        route.acknowledged = True
        self.source.routes[family].acknowledge(episode)

    def step(self, row):
        signals = self.source.update(row)
        for family, item in signals.items():
            event = self.routes[family].route(item)
            item.update(baseline_event=item["event"], baseline_page=item["page"],
                        event=event, page=event in ("initial", "escalation"))
        return signals
