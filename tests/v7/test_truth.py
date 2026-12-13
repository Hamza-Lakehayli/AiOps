import pytest

from lab7.truth import episodes, measurements
from ops7.rules import Condition, detect


def test_thresholds_deadlines_and_censored_recovery():
    calls = [(50,201,1000)]*49+[(50,504,2000),(50,402,0)]
    jobs = [(0,119)]*17+[(0,120),(0,121),(0,120)]
    values = dict(measurements(calls,jobs,60,125))
    assert values[60]["checkout_errors"] is False
    assert values[60]["checkout_latency"] is None
    assert values[120]["fulfilment_delay"] is None
    assert values[125]["fulfilment_delay"] is False
    jobs[-1] = (0,None)
    assert episodes([], jobs, 0, 180)["pending"] == {"fulfilment_delay":125}
    assert episodes([], jobs, 0, 500)["episodes"] == [
        dict(family="fulfilment_delay",onset=125,confirmed=185,recovered=None)]


def test_independent_client_loss_and_sustained_recovery():
    attempts = [(t,504 if t<80 else 201,10) for t in range(350)]
    result = episodes(attempts,[],0,350)["episodes"]
    assert result == [dict(family="checkout_errors",onset=50,confirmed=80,recovered=260)]
    view = {60:dict(quality={"gateway":"ready"},business=[(10,"gateway",dict(
        stage="checkout",result="ok",elapsed_ms=11))]*60),900:dict(quality={},business=[])}
    assert detect({},60,view)[0]["state"] == "healthy"
    assert episodes([],[],0,350)["episodes"] == []
    assert detect({},60,view)[0]["state"] == "healthy"


def test_missing_data_preserves_open_episode_and_resets_recovery():
    state = Condition()
    def step(t,value):
        return state.update("checkout_latency",t,value,60)["state"]
    for t in range(0,35,5):
        decision = step(t,1001)
    assert decision == "confirmed"
    assert step(35,1000) == "recovering"
    assert step(40,None) == "unknown"
    assert step(45,1050) == "confirmed"
    for t in range(50,170,5):
        assert step(t,100) == "recovering"
    assert step(170,100) == "recovered"
    with pytest.raises(ValueError):
        step(170,100)
