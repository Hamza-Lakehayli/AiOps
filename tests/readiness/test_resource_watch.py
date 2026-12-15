from contextlib import closing
import json
import sqlite3

import pytest

from ops86.resource_watch import ResourceWatch


def sample(t):
    return dict(memory=40+t,scratch=10,measured=t,accepted=t+1,completed=t,memory_limit=100,scratch_limit=100)


@pytest.mark.parametrize("change",["wrong","stale","missing","flat","reversal","gap","dead","duplicate"])
def test_latest_observation_required(tmp_path,change):
    w = ResourceWatch(tmp_path/"watch.sqlite","one",dict(memory=100,scratch=100))
    for t in range(0,16,2):
        w.ingest("one",sample(t),t)
    assert w.current("one","memory_pct",14) and not w.current("two","memory_pct",14)
    assert not w.current("one","memory_pct",20)
    t = 24 if change=="gap" else 14 if change=="duplicate" else 16
    p = sample(t)
    if change=="missing":
        p["memory_limit"]=0
    if change=="flat":
        p["completed"]=14
    if change=="reversal":
        p["memory"]=51
    assert not w.ingest("two" if change=="wrong" else "one",p,t+6 if change=="stale" else t,alive=change!="dead")
    assert not w.current("one","memory_pct",t)
    assert any(e["kind"]=="confirmed" for e in w.events)
    with closing(sqlite3.connect(w.path)) as db:
        stored = [json.loads(row[0]) for row in db.execute("SELECT body FROM witness ORDER BY rowid")]
    assert stored==w.events and stored[0]["kind"]=="watch"


def test_stalled_progress_and_loss_are_separate(tmp_path):
    w = ResourceWatch(tmp_path/"watch.sqlite","one",dict(memory=100,scratch=100))
    for t in range(0,20,2):
        assert not w.ingest("one",dict(sample(t),completed=0),t)
    w.ingest("one",{},21,alive=False)
    assert {"stalled","vanished"}<={e["kind"] for e in w.events}
    for t in range(22,48,2):
        assert not w.ingest("one",sample(t),t)


@pytest.mark.parametrize("arrivals,strategy",[(9,"drain"),(10,"contain"),(15,None)])
def test_scoped_worker_queue_is_based_on_real_completed_windows(tmp_path,arrivals,strategy):
    from lab_thesis.observe import Target
    target = Target(tmp_path,"worker")
    for t in range(0,55,5):
        point = dict(sample(t),elapsed=t,accepted=arrivals*t//5,completed=t,oldest=t*(1-5/arrivals))
        target.observe(t,point,True)
    assert (target.reserve or {}).get("strategy")==strategy
    if strategy=="contain":
        assert target.reserve["assisted_wait_s"]<90<target.reserve["passive_wait_s"]
        assert target.reserve["assisted_depth"]>=target.reserve["depth"]
        assert not target.reserve["authority"]
    target.observe(52,dict(point,elapsed=52),True)
    assert target.reserve is None
    target.observe(55,dict(sample(55),elapsed=55,oldest=0,accepted=110,completed=110),True)
    assert target.reserve is None
