import pytest
from ops7.policy import Qualification
from lab7.release import acceptable,decision,paired
from lab7.workloads import manifest


def test_no_approval_with_harm_or_weak_evidence():
    base=dict(positive=50,early_95={"bounds":[.01,.2]},pairs={"induced":0},completed=100,
              pending=1,errors=1,timeouts=0,delay_ms=120,delayed_s=30,restricted_ms_p50_p95=[1,100],duty=.1)
    assert acceptable(base,base)
    for harm in (dict(pending=2),dict(timeouts=1),dict(delay_ms=121),dict(delayed_s=31),dict(duty=.11),
                 dict(early_95={"bounds":[0,.1]}),dict(pairs={"induced":1}),dict(restricted_ms_p50_p95=[1,106])):
        assert not acceptable(base,base|harm)
    assert decision({},False)==("not_eligible",None)
    assert decision({},True)==("insufficient_evidence",None)


def test_real_replica_enforces_negative_decision_on_every_arm():
    record=manifest({"main":1},800000)[0]
    gate=Qualification("fixture",("failed",))
    sample=paired(record,gate,None,None)
    assert len(sample["arms"])==5
    assert all(r["starts"]==0 and r["pair"]["net"]==0 and r["cost_s"]==0 for r in sample["arms"].values())
    with pytest.raises(ValueError):
        paired(dict(record,digest="corrupt"),gate,None,None)
