import pytest

from ops75.observations import Bin
from ops751.alerts import Alerts,Route


def test_reminders_require_new_evidence_and_ack_is_per_episode():
    route=Route("fulfilment_delay")
    assert route.update(0,"confirmed",.1)=="initial"
    for t in range(5,905,5):
        assert route.update(t,"confirmed",.1) is None
    for t in range(905,965,5):
        assert route.update(t,"confirmed",.3) is None
    assert route.update(965,"confirmed",.3)=="escalation"
    assert route.update(1900,"confirmed",.8) is None
    assert route.update(1905,"unknown",None)=="visibility_lost" and route.first==0
    assert route.update(1910,"recovered",0)=="recovered"
    assert route.update(2000,"confirmed",.1)=="initial"
    with pytest.raises(ValueError):
        route.acknowledge(0)
    route.acknowledge(2000)
    for t in range(2005,3010,5):
        assert route.update(t,"confirmed",.5) is None
    with pytest.raises(ValueError):
        route.update(3005,"confirmed",.5)


def test_partial_single_bad_bin_advisory_only_and_gap_never_recovers():
    engine=Alerts()
    events=[]
    for i in range(1,45):
        calls=None if i%4==0 else ((500 if i==13 else 201,40),)*5
        result=engine.update(Bin(i*5,calls))["checkout_errors"]
        events.append(result["event"])
    assert "advisory" in events and "initial" not in events
    for i in range(45,80):
        calls=None if i%4==0 else ((500,40),)*5
        events.append(engine.update(Bin(i*5,calls))["checkout_errors"]["event"])
    assert events.count("initial")==1
    for i in range(80,120):
        decision=engine.update(Bin(i*5))["checkout_errors"]
    assert decision["state"]=="unknown" and decision["episode"] is not None
    assert Alerts("other/lab/checkout").routes["checkout_errors"].first is None


def test_fifo_head_fraction_preserves_120_second_deadline():
    engine=Alerts()
    for i in range(1,181):
        result=engine.update(Bin(i*5,(),136,135.9,5,5))["fulfilment_delay"]
    assert result["value"]==pytest.approx(16/300)
    assert result["state"]=="degraded"
    result=engine.update(Bin(905,(),120,120,5,5))["fulfilment_delay"]
    assert result["value"]==0 and result["state"]=="healthy"
