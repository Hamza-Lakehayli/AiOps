import pytest

from lab754 import protocol
from ops75.observations import Bin
from ops754.confidence import Confidence, Corroborated, bucket


def assess(model, t, eta, age=50):
    row = Bin(t, (), 80, age, 8, 2)
    delay = dict(state="healthy", episode=None, event=None)
    forecast = dict(age_s=age, slope=.5, eta_s=eta, arrivals_s=1.6, completions_s=.4)
    return model.step(row, delay, dict(usable=True, forecast=forecast), t+1)


def test_self_clearance_and_missing_support_defer_until_imminent():
    estimate = dict(age_s=50, arrivals_s=1.6, completions_s=.4, slope=.5)
    key = bucket(estimate, [Bin(5, (), 80, 50, 8, 2)])
    for groups in ({}, {key:dict(n=24, clear_rate=.5)}):
        policy = Confidence(groups, {"5:5":dict(eta_s=114)})
        assert assess(policy, 5, 120)["level"] == "watch"
        assert not assess(policy, 10, 115)["event"]
        assert not assess(policy, 15, 45)["event"]
        result = assess(policy, 20, 40)
        assert result["event"] == "warning" and result["level"] == "critical"
        assert not result["authority"]


def test_corroboration_and_urgency_do_not_duplicate_notifications():
    policy = Confidence({"0:0:1:0:2":dict(n=30, clear_rate=.16)}, {"5:5":dict(eta_s=119)})
    assess(policy, 5, 120)
    assert assess(policy, 10, 115)["event"] == "warning"
    assess(policy, 15, 40)
    assert assess(policy, 20, 35)["event"] == "urgency_update"
    assert not assess(policy, 25, 30)["event"]
    with pytest.raises(ValueError):
        assess(policy, 25, 30)


def test_partial_gateway_cannot_create_confirmation_from_silence():
    engine = Corroborated()
    for t in range(5, 65, 5):
        engine.update(Bin(t, ((503, 200),)*6))
    engine.update(Bin(65))
    assert engine.update(Bin(70))["checkout_errors"]["visibility"] == "corroborated"
    assert engine.update(Bin(75))["checkout_errors"]["state"] == "unknown"
    assert engine.conditions["checkout_errors"].onset is None


def test_holdout_cannot_be_used_to_fit_clearance():
    with pytest.raises(ValueError):
        protocol.tape(next(protocol.records()), True)
    with pytest.raises(ValueError):
        protocol.tape(next(protocol.records(True)))
