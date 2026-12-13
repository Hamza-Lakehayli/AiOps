import pytest
from lab7 import effects,recovery
from lab7.arms import Trial
from lab7.replay import simulate
from lab7.workloads import Recipe,generate


def arm(onset,t=None):
    return dict(onset=onset,leases=[] if t is None else [dict(start=t,alert=t-30)],starts=int(t is not None))


def test_early_only_earns_credit_and_late_effects_stay_separate():
    base = arm(2000)
    assert effects.classify(base,arm(None,1900))["early_net"]==1
    for at in (2000,2001):
        assert effects.classify(base,arm(None,at))["kind"]=="interrupted"
    assert effects.classify(base,arm(2400,1900))["kind"]=="displaced"
    assert effects.classify(arm(None),base)["early_net"]==-1
    assert effects.classify(arm(None),arm(None))["kind"]=="neither"
    with pytest.raises(ValueError):
        effects.classify(base,arm(None))


def test_no_recovery_credit_from_censoring_or_dropped_orders():
    episode=dict(onset=2400,confirmed=2460,recovered=None)
    assert recovery.followup([episode],[episode],[])["treated"]==600
    with pytest.raises(ValueError):
        recovery.followup([episode],[episode],[dict(start=2401)])
    tape = generate(Recipe("main","steady",0,800000,2000,True))
    run = simulate(tape)
    run.keys.pop()
    with pytest.raises(ValueError):
        effects.inspect_trial(tape,Trial("passive",run,[],"test"))
