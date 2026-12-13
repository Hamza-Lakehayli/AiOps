import pytest

from lab752 import evaluate,metrics
from ops7.rules import FAMILIES
from ops75.observations import Bin


def test_unknown_does_not_forge_exposure_and_no_duplicate_initial_pages():
    rows=[Bin(t,((201,25),)*5,0,0,5,5) for t in range(5,905,5)]
    rows.extend(Bin(t,((503,25),)*5,0,0,5,5) for t in range(905,2005,5))
    spans=dict.fromkeys(FAMILIES,[])
    spans["checkout_errors"]=[dict(onset=905,confirmed=935,recovered=None)]
    detected,exposure,*_=evaluate.observe(rows,spans)
    assert exposure["gateway"]==1100
    for data in detected["checkout_errors"].values():
        assert data["counts"]["useful"]==1 and data["events"]["initial"]==1
    old=detected["checkout_errors"]["v751"]
    new=detected["checkout_errors"]["v752"]
    assert old["counts"]["repeated"]==1 and old["events"]["escalation"]==1
    assert new["counts"]=={"useful":1} and new["events"]["worsening_update"]==1
    gap=[Bin(t) for t in range(5,1005,5)]
    assert not evaluate.observe(gap,spans)[1]


def test_pairing_and_gates_refuse_incomplete_data():
    with pytest.raises(ValueError):
        evaluate.check_batch([{"key":"k","recipe":{"profile":"x"}}],[])
    assert metrics.decision({})["offline"]=="hold"
    with pytest.raises(ValueError):
        metrics.group([],False)
