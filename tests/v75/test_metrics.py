import pytest

from lab75.metrics import paired,warnings,verdict


def test_lag_counts_and_no_false_credit():
    base=dict(events=[dict(onset=1200,recovered=1500)],
              rows=[dict(tick=900,features={"depth":1},scores={"trend":10})])
    policy=dict(method="trend",threshold=1,persistence=1)
    assert warnings(base,policy)["counts"]=={"late":1}
    base["events"][0]["onset"]=1201
    row=warnings(base,policy)
    assert row["counts"]=={"useful":1} and row["opportunities"]==1
    scores=paired([dict(v7=row,v75=row)],["test"],.65)
    assert scores["gain_95"]["bounds"]==[0,0] and "support" in scores["v75"]["failures"]
    with pytest.raises(ValueError):
        paired([dict(v7=row,v75=dict(row,total=2))],["test"],.65)


def test_incomplete_cohort_refuses_release():
    matched=dict(v7=dict(useful=1),v75=dict(failures=[],useful=2),gain_95=dict(bounds=[.1,.2]))
    results={name:dict(runs=1600,detection={"fulfilment_delay":matched},forecast=matched)
             for name in ("test","shift","test_stress","shift_stress")}
    results["shift"]["runs"]=1599
    result=verdict(results,dict(method="trend"))
    assert result["offline"]=="hold" and not result["authority"]
