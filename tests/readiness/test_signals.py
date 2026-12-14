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


def test_change_preserves_original_case_and_suspends_review_across_restart(tmp_path):
    p = Probe(tmp_path)
    p.send(duration=700)
    p.send(duration=700)
    case, = p.monitor.active.values()
    original = deepcopy(case)
    p.send(503)
    assert not p.monitor.review_state(case,p.now)["eligible"] and "current_signal" not in case
    for _ in range(3):
        p.send(503)
    assert case["current_signal"]["category"]=="http_5xx"
    assert case["current_signal"]["value"]==503 and case["current_signal"]["at"]==p.now
    assert all(case[k]==original[k] for k in ("id","proposal","evidence","onset","inquiry"))
    restored = Probe(tmp_path)
    restored.now = p.now
    item, = restored.monitor.incidents.values()
    assert item["current_signal"]==case["current_signal"]
    restored.send(duration=700)
    assert not restored.monitor.review_state(item,restored.now)["eligible"]
    restored.send(duration=750)
    assert restored.monitor.review_state(item,restored.now)["eligible"]
    assert "current_signal" not in item
    restored.send(502)
    restored.send(503)
    for _ in range(3):
        restored.send()
    assert item["resolved"] and "current_signal" not in item and len(restored.monitor.incidents)==1


def test_probe_denominators_distinguish_transport_and_missing_status(tmp_path):
    p = Probe(tmp_path)
    p.send(404)
    p.send(404)
    row = p.app.describe(p.now)
    assert (row["probe_failures"],row["probe_count"],row["server_errors"],row["responses"])==(2,2,0,2)
    p.send(503,error="Connexion impossible")
    assert "status" not in p.app.samples[-1]["fields"]
    p.send(None)
    row = p.app.describe(p.now)
    assert row["transports"]==1 and row["contract_errors"]==1 and row["server_errors"]==0
    assert row["probe_count"]==row["probe_failures"]==3 and row["responses"]==2
    assert p.app.describe(p.now+61)["error_rate"] is None


def test_two_rolling_breaches_can_confirm_on_a_successful_request(tmp_path):
    p = Probe(tmp_path)
    for _ in range(29):
        p.send()
    p.send(503)
    assert not p.monitor.active
    p.send()
    item, = p.monitor.snapshot()["incidents"]
    rule, = item["detection"]["rules"]
    assert item["reason"]==item["onset"]["reason"]=="error_rate" and item["detection"]["status"]==200
    assert rule["observed"]==1/30 and rule["count"]==30 and rule["threshold"]==.02
