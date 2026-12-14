from copy import deepcopy

import pytest

from ops86.monitor import Monitor


class Probe:
    def __init__(self, home):
        self.now = 1800000000
        self.monitor = Monitor(home,18790,lambda:self.now)
        self.app = self.monitor.apps["aiops"]
        self.app.learner.clock = self.app.learner.journal.clock = self.monitor.clock
        self.sequence = 0

    def send(self, status=200, duration=12, *, gap=2, age=0, uid=None, error=None):
        self.now += gap
        self.sequence += 1
        event = dict(namespace=self.app.policy["namespace"],service="http",version="v1",
                     id=uid or str(self.sequence),at=self.now-age,duration_ms=duration)
        if status is not None:
            event["status"] = status
        return self.monitor.ingest(self.app,event,probe_error=error)


@pytest.mark.parametrize("first,second",[
    (dict(status=404),dict(duration=750)),
    (dict(status=503),dict(status=503,gap=22)),
    (dict(status=503,age=9),dict(status=503)),
    (dict(status=503),dict(status=503,age=3)),
    (dict(status=503),dict(status=504,error="Délai de connexion dépassé")),
])
def test_mixed_stale_and_reversed_signals_do_not_confirm(tmp_path,first,second):
    probe = Probe(tmp_path)
    probe.send(**first)
    probe.send(**second)
    assert not probe.monitor.incidents


def test_unique_requests_same_instant_and_fresh_recovery(tmp_path):
    p = Probe(tmp_path)
    p.send(503,uid="first")
    assert p.send(503,uid="first",gap=0)["reason"]=="duplicate"
    assert not p.monitor.active
    p.send(502,gap=0)
    case, = p.monitor.active.values()
    p.send()
    p.send(None)
    p.send()
    assert p.monitor.snapshot()["incidents"][0]["healthy_streak"]==1
    p.now += 11
    assert p.monitor.snapshot()["incidents"][0]["healthy_streak"]==0
    p.send()
    p.send()
    assert not case["resolved"]
    p.send()
    assert case["resolved"]==p.now


def test_host_unknown_and_gap_restart_confirmation(tmp_path):
    p = Probe(tmp_path)
    for value,gap in [(95,1),(94,1),(None,1),(96,1),(95,11),(94,1),(96,1)]:
        p.now += gap
        p.monitor.detect("host","cpu",None if value is None else True,"CPU ≥ 90 %",
                         dict(at=p.now,observed=value,threshold=90),{},3)
    case, = p.monitor.active.values()
    assert case["onset"]["at"]==p.now-2 and case["opened"]==p.now
