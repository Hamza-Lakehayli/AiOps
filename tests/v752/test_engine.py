from ops75.observations import Bin
from ops752.alerts import Router, Escalation
from ops752.forecast import band, ShortWarnings, project
import pytest


def decision(tick,value,event=None,state="confirmed"):
    return dict(tick=tick,family="fulfilment_delay",value=value,event=event,state=state)


def test_escalation_requires_a_new_tier_not_a_timer():
    router=Escalation()
    assert router.route(decision(0,.08,"initial"))=="initial"
    assert router.route(decision(900,.42,"escalation"))=="worsening_update"
    for tick in range(905,965,5):
        assert router.route(decision(tick,.51)) is None
    assert router.route(decision(965,.55))=="escalation"
    assert router.route(decision(2000,.8)) is None
    router.route(decision(2010,0,"recovered","recovered"))
    assert router.episode is None
    router.route(decision(2100,.55,"initial"))
    assert router.route(decision(3090,.95,"escalation"))=="worsening_update"


def test_early_severity_and_gap_do_not_become_repeat_pages():
    router=Escalation()
    router.route(decision(0,.1,"initial"))
    for tick in range(840,900,5):
        router.route(decision(tick,.7))
    assert router.route(decision(900,.7))=="severity_update"
    assert router.route(decision(1000,None,"visibility_lost","unknown"))=="visibility_lost"
    assert router.episode==0
    assert router.route(decision(2000,.9)) is None
    scoped=Router()
    with pytest.raises(ValueError):
        scoped.acknowledge("foreign","fulfilment_delay",0)


def test_horizon_edges_and_pressure_progression():
    assert [band(t) for t in (0,1,60,61,180,181,299,300,600,601)]==[
        None,"imminent","imminent","near","near",None,None,"early","early",None]
    engine=ShortWarnings()
    delay=dict(event=None,episode=None,state="healthy")
    events=[]
    for i in range(1,140):
        age=max(0,i-85)*2.5
        row=Bin(i*5,(),2*age,age,10,5 if age else 10)
        signal=engine.step(row,delay,i*5+1)
        if signal["event"]:
            events.append((signal["band"],signal["event"]))
    assert events==[("near","warning"),("imminent","urgency_update")]
    assert not engine.step(Bin(700),delay,710)["usable"]
    assert not engine.step(Bin(705),dict(delay,episode=1),706)["usable"]


def test_stable_spike_or_missing_observations_are_not_a_forecast():
    history=[Bin(i*5,(),50,20,10,11) for i in range(1,85)]
    assert project(history)["eta_s"] is None
    assert project(history[:-2]+[Bin(415),Bin(420)]) is None
