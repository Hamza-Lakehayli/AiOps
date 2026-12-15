from pathlib import Path

import pytest

from lab952.study import METHODS,simulate
from ops84.policy import compile_policy
from ops86.server import create_app
from ops952.queues import QueueEvidence


def window(incoming,done):
    return dict(seconds=5,arrivals=incoming,completed=done,reserve_per_s=6)


@pytest.mark.parametrize("incoming,done,cause",[(70,50,"demand"),(50,35,"slowdown"),(70,35,"unknown")])
def test_conservation_and_competing_explanations(incoming,done,cause):
    series = QueueEvidence()
    for i in range(7):
        series.add(i*5,20,2,window(50,50))
    for i in range(1,4):
        series.add(30+i*5,20+i*(incoming-done),2+5*i*(incoming-done)/incoming,window(incoming,done))
    result = series.assess(45,30)
    assert result["cause"]==cause and result["state"]=="projected"
    assert not result["authority"] and result["prior_end"]==30
    assert series.assess(56,30)["state"]=="stale"
    series.add(50,900,10,window(50,50))
    assert series.assess(50,30)["state"]=="inconsistent"


def test_gap_conflict_and_no_baseline():
    series = QueueEvidence()
    for i in range(4):
        series.add(5*i,20+i*20,2+i*1.5,window(70,50))
    assert series.assess(15,30)["cause"]=="unknown"
    series.add(30,140,11,window(70,50))
    assert series.assess(30,30)["state"]=="gap"
    series.add(30,141,11,window(70,50))
    assert series.assess(30,30)["state"]=="conflict"


def test_live_scope_and_invalidation(tmp_path):
    m = create_app(tmp_path,18952,collect=False).state.monitor
    namespace = "studio/lab/export/renderer"
    policy = compile_policy([Path("knowledge/cold-start/renderer.md")],namespace)
    m.register("export","Export",None,policy)
    app = m.apps["export"]
    for i in range(10):
        now = 1200+i*5
        m.clock = app.learner.clock = app.learner.journal.clock = lambda:now
        n = max(0,i-6)
        event = dict(namespace=namespace,service="rendu",version="v3",at=now,id=str(i),
                     queue_depth=5+2*n,oldest_age_s=1+n,queue_window=window(12 if n else 10,10))
        assert m.ingest(app,event)["status"]!="rejected"
    row, = m.snapshot()["queue_evidence"]
    assert row["cause"]=="demand" and row["app"]=="export" and not row["authority"]
    assert row["refs"][0] in policy["references"]
    now += 5
    event.pop("queue_window")
    m.ingest(app,dict(event,at=now,id="partial"))
    assert m.snapshot()["queue_evidence"][0]["state"]=="interval"


def test_unavailable_and_interruption_cannot_start_a_reserve():
    rows = [(10,10,True,True)]*40+[(14,10,True,False)]*120
    passive,first,_ = simulate(rows)
    assert first and passive["late"]>0
    for arm in METHODS:
        result,_,_ = simulate(rows,arm)
        assert result["completed"]==passive["completed"]
        assert not result["starts"] and result["late"]==passive["late"]
        lost,_,_ = simulate(rows[:60]+[(14,10,False,True)]*100,arm)
        assert not lost["starts"]
