"""Observational sidecar. V8.4 remains the sole source of documented decisions."""

from dataclasses import dataclass, field
import time

from ops84.stream import Monitor
from .baseline import MAX_ROWS, summarize
from .patterns import concerning, template
from .store import Journal

FLAGS = {"maintenance", "deployment", "synthetic", "incident", "gap", "uncertain"}


@dataclass
class Minute:
    start: int
    rows: list = field(default_factory=list)
    reasons: set = field(default_factory=set)
    breaches: set = field(default_factory=set)
    signatures: set = field(default_factory=set)


class Learner:
    def __init__(self, policy, home, clock=time.time):
        self.clock = clock
        self.base = Monitor(policy)
        self.journal = Journal(home, self.base.ref, clock)
        self.active = {}
        self.total = 0

    def close(self, now=None):
        now = self.clock() if now is None else now
        closed = []
        for service, minute in list(self.active.items()):
            if now < minute.start+60:
                continue
            required = set(self.base.policy["required"].get(service, []))
            window = summarize(service, minute.start, minute.rows, minute.reasons, required)
            window.update(breaches=sorted(minute.breaches), signatures=sorted(minute.signatures))
            closed.append(self.journal.record(window))
            self.total -= len(minute.rows)
            del self.active[service]
        return closed

    def ingest(self, raw):
        now = self.clock()
        closed = self.close(now)
        record = dict(raw) if isinstance(raw, dict) else {}
        flags = record.pop("exclude", [])
        if not isinstance(flags, list) or any(not isinstance(f, str) or f not in FLAGS for f in flags):
            report = self.base.reject("invalid_exclusion")
        else:
            report = self.base.ingest(record, now)
        output = dict(cold=report, closed=closed, authority=False)
        if report["status"] == "rejected":
            if report["reason"] not in ("duplicate", "scope", "service"):
                for minute in self.active.values():
                    minute.reasons.add("gap")
            return output
        event = next(reversed(self.base.events.values()))
        service = event["service"]
        start = int(now//60)*60
        minute = self.active.setdefault(service, Minute(start))
        minute.reasons.update(flags)
        if event["at"] < start or minute.rows and event["at"] < minute.rows[-1]["at"]:
            minute.reasons.add("out_of_order")
            return output
        if self.total >= MAX_ROWS or report["truncated"]:
            minute.reasons.add("capacity")
            return output
        if now-event["at"] > 5:
            minute.reasons.add("gap")
        shape = template(record.get("message") or record.get("code", ""))
        if concerning(shape) or event["fields"].get("status", 0) >= 500:
            minute.reasons.add("error")
        if event["code"]:
            minute.signatures.add(event["code"])
        if report["status"] in ("symptom", "suspected", "conflicting"):
            minute.reasons.add("incident")
        for evidence in report["evidence"].values():
            if evidence["breach"] and evidence["service"] == service:
                minute.breaches.add(evidence["metric"])
                minute.reasons.add("breach")
        minute.rows.append(dict(at=event["at"], fields=event["fields"], shape=shape))
        self.total += 1
        return output
