"""Chronological local fixtures. The injected labels stay outside the stream."""

from pathlib import Path
from random import Random

from ops84.policy import compile_policy
from ops85.stream import Learner

FIRST = 8_500_000
DOCS = Path(__file__).resolve().parents[1]/"knowledge/cold-start"
APPS = {
    "dispatch": ("parcel/lab/route/dispatch", "portal", "v2"),
    "renderer": ("studio/lab/export/renderer", "exports", "v4"),
}


class Trial:
    """Test controller with an isolated clock and a separate empty state directory."""
    def __init__(self, home, app, seed):
        self.namespace, self.service, self.version = APPS[app]
        policy = compile_policy([DOCS/(app+".md")], self.namespace)
        self.now = 86400
        self.rng = Random(seed)
        self.source = f"private-customer-{seed}"
        self.engine = Learner(policy, home, lambda:self.now)
        if self.engine.journal.inspect()["revision"] or self.engine.journal.inspect()["counts"]:
            raise ValueError("Expected a cold workspace")

    def window(self, duration, *, count=20, pattern="usual", exclusion=None, delay=False):
        start = self.now
        first_alert = None
        for i in range(count):
            self.now = start+60*i/count
            phase = "started" if i < count//2 else "completed"
            if pattern == "reverse":
                phase = "completed" if i < count//2 else "started"
            if pattern == "retry":
                phase = "retry" if i < count//2 else "completed"
            if pattern == "cache":
                phase = "cache hit"
            event = dict(namespace=self.namespace, service=self.service, version=self.version,
                         at=self.now-(7 if delay and i == count-1 else 0),
                         id=f"{self.source}-{start}-{i}", trace=f"trace-{i}",
                         duration_ms=round(duration*self.rng.uniform(.94, 1.06), 2), status=200,
                         message=f"INFO request {self.source} order {self.rng.randrange(10**9)} {phase}")
            if exclusion:
                event["exclude"] = [exclusion]
            output = self.engine.ingest(event)
            base = output["cold"]
            if base["status"] == "rejected" or base["authority"] or output["authority"]:
                raise ValueError("Unexpected control result")
            if base["status"] in ("symptom", "suspected", "conflicting") and first_alert is None:
                first_alert = self.now-start
        self.now = start+60
        item, = self.engine.close()
        if item["authority"] or item["comparison"]["authority"] or item["shadow"]["authority"]:
            raise ValueError("Unexpected authority")
        return item, first_alert

    def healthy(self, duration, count=20):
        item, _ = self.window(duration, count=count)
        self.engine.journal.review(item["ref"], "healthy")
        return item

    def confirm(self, number):
        item, _ = self.window(420)
        ref = item["ref"]
        self.engine.journal.review(ref, "incident", incident=f"training-{number}", proposal="network_delay")
        self.engine.journal.confirm(ref, "dependency_latency", "configuration", "recovered")
        return item
