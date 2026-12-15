import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from lab_readiness.controller import POLICY,SCOPE
from lab_thesis.renderer import Renderer,commit_report,retry_busy
from lab_thesis.respond import Protection
from lab_thesis.witness import schedule
from lab_thesis.workload import checkout
from ops86.monitor import Monitor
from ops86.forecasts import Forecasts
from shop.common import Purchase,initialize,transaction
from shop.orders import SCHEMA,submit_once
from shop.worker import claim_next


def test_completion_error_rolls_back_report_and_claim(tmp_path):
    store = tmp_path/"orders.sqlite"
    initialize(store,SCHEMA+"""
        CREATE TABLE reports(id TEXT PRIMARY KEY,digest TEXT,preview TEXT,pages INTEGER);
        CREATE TRIGGER interrupt BEFORE INSERT ON receipts WHEN NEW.stage='completed'
        BEGIN SELECT RAISE(ABORT,'interrupted'); END;""")
    job, = schedule(7000,[0])
    submit_once(store,Purchase(**job.body()),lambda _:"authorized")
    claim = claim_next(store,"primary")
    report = Renderer("memory",tmp_path).report(job.body())
    with pytest.raises(sqlite3.IntegrityError,match="interrupted"):
        commit_report(store,claim,report)
    with transaction(store) as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0]==0
        assert db.execute("SELECT finished FROM jobs").fetchone()[0]==0
        assert db.execute("SELECT status FROM orders").fetchone()[0]=="accepted"
        db.execute("DROP TRIGGER interrupt")
        db.execute("UPDATE jobs SET expires=0")
    replacement = claim_next(store,"reserve")
    assert not commit_report(store,claim,report)
    assert commit_report(store,replacement,report)
    assert not commit_report(store,replacement,report)
    with transaction(store,write=False) as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0]==1
        assert db.execute("SELECT count(*) FROM receipts WHERE stage='completed'").fetchone()[0]==1


@pytest.mark.parametrize("status,codes",[(503,[503,201]),(402,[402])])
def test_retry_reuses_request_key_and_records_original_response(status,codes):
    job, = schedule(7001,[0])
    http = Mock()
    http.post.side_effect=[SimpleNamespace(status_code=status),
                           SimpleNamespace(status_code=201,json=lambda:dict(order_id="abc"))]
    result = checkout(http,{},job,0)
    assert result["attempt_status"]==codes
    assert all(call.kwargs["json"]==job.body() for call in http.post.call_args_list)


def test_only_transient_sql_contention_is_retried():
    busy = sqlite3.OperationalError("busy")
    busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
    locked = Mock(side_effect=[busy,"stored"])
    assert retry_busy(locked)=="stored" and locked.call_count==2
    disk = sqlite3.OperationalError("full")
    disk.sqlite_errorcode = sqlite3.SQLITE_FULL
    full = Mock(side_effect=disk)
    with pytest.raises(sqlite3.OperationalError,match="full"):
        retry_busy(full)
    full.assert_called_once()


@pytest.mark.parametrize("interrupt",[False,True])
def test_equal_capacity_setup_rechecks_before_one_scoped_start(tmp_path,interrupt):
    arms = [SimpleNamespace(identity=k) for k in ("a","b")]
    guard = Protection(tmp_path,arms,1)
    guard.notify = Mock()
    for t in range(0,46,5):
        frame = dict(measured=t-.1,queue_at=t-.05,elapsed=t,accepted=t*2,completed=t,oldest=t/2,
                     memory=1,memory_limit=256*2**20,scratch=0,scratch_limit=64*2**20)
        if t==45 and interrupt:
            frame.update(accepted=t,oldest=0)
        for i,arm in enumerate(arms):
            guard(SimpleNamespace(elapsed=lambda:t+.01,uid="trial"),i,arm,t,frame,None)
    if interrupt:
        guard.notify.assert_not_called()
        assert guard.action is None
    else:
        guard.notify.assert_called_once_with(arms[1],None,"apply")
        assert guard.action["family"]=="queue" and guard.action["lease"]<=180
        assert guard.action["requested"]>=guard.action["warning"]+30


def queue_source(home,legacy=False):
    now = 1800000000
    monitor = Monitor(home,18790,lambda:now,legacy_fifo=legacy)
    monitor.register("render","Renderer",None,POLICY)
    app = monitor.apps["render"]
    app.learner.clock = app.learner.journal.clock = monitor.clock
    def send(depth,age):
        nonlocal now
        now += 5
        event = dict(namespace=SCOPE,id=str(now),at=now,service="rendu",version="v3")
        if depth is not None:
            event["queue_depth"]=depth
        if age is not None:
            event["oldest_age_s"]=age
        return monitor.ingest(app,event)
    return monitor,send


def test_separate_queue_limits_and_recovery_require_fresh_evidence(tmp_path):
    m,send = queue_source(tmp_path)
    send(81,20)
    send(70,91)
    assert not m.active
    send(60,95)
    case, = m.active.values()
    assert case["reason"]=="oldest_age" and case["inquiry"]["verdict"]=="symptom"
    assert case["inquiry"]["candidates"][0]["title"]=="Âge de tête hors limite"
    assert case["proposal"]["kind"]=="capacity" and not case["proposal"]["authority"]
    send(90,40)
    send(91,42)
    assert case["current_signal"]["category"]=="queue_depth" and case["contradicted"]
    for _ in range(3):
        send(5,None)
    assert not case["resolved"]
    for _ in range(3):
        send(80,90)
    assert case["resolved"] and len(m.incidents)==1


def test_original_joint_mechanism_and_frozen_fifo_1_unchanged(tmp_path):
    m,send = queue_source(tmp_path/"legacy",True)
    send(81,12)
    send(85,15)
    assert not m.active
    for legacy in (True,False):
        m,send = queue_source(tmp_path/str(legacy),legacy)
        send(87,95)
        send(88,97)
        case, = m.active.values()
        assert case["reason"]=="backlog" and case["inquiry"]["verdict"]=="supported"


def test_stale_depth_cannot_turn_later_age_into_joint_mechanism(tmp_path):
    m,send = queue_source(tmp_path)
    send(81,20)
    send(None,91)
    assert not m.active
    send(None,92)
    case, = m.active.values()
    assert case["reason"]=="oldest_age" and case["inquiry"]["verdict"]=="symptom"
    assert "queue_depth" in case["evidence"]["missing"]["rendu"]
    assert {r["metric"] for r in case["evidence"]["evidence"].values()}=={"oldest_age"}


def test_forecast_quiet_period_never_revives_plan_or_hides_material_escalation(tmp_path):
    f = Forecasts(tmp_path/"watch.sqlite",0)
    points = []
    def publish(t,v):
        points.append(dict(at=t,cpu=v))
        f.update([("host","machine",points,"cpu",90)],t)
        return f.outlooks[0]["state"]
    for t in range(0,22,2):
        publish(t,48+t)
    before, = f.active.values()
    assert before["proposal"]["state"]=="pending"
    assert publish(22,66)=="no_crossing"
    assert publish(24,69)=="quiet" and not f.active
    assert f.history[0]["id"]==before["id"] and before["proposal"]["state"]=="expired"
    assert publish(26,79)=="imminent"
    after, = f.active.values()
    assert after["id"]!=before["id"] and not after.get("proposal")


@pytest.mark.parametrize("reset",["gap","crossing"])
def test_quiet_period_resets_on_gap_or_crossing(tmp_path,reset):
    f = Forecasts(tmp_path/"watch.sqlite",0)
    def update(values):
        f.update([("a","s",[dict(at=t,g=v) for t,v in values],"g",90)],values[-1][0])
    points = [(2*i,50+4*i) for i in range(6)]
    update(points)
    update(points+[(12,68)])
    if reset=="gap":
        update([(24+t,v) for t,v in points])
    else:
        update(points+[(12,68),(14,90)])
        update(points+[(12,68),(14,90),(16,69),(18,70),(20,71)])
    assert f.active


def test_muted_watch_still_matures_after_ten_seconds_of_new_evidence(tmp_path):
    f = Forecasts(tmp_path/"data.sqlite",0)
    points = []
    for i,v in enumerate([50,55,60,65,70,75,73,76,77,78,79,80,81]):
        points.append(dict(at=i*2,cpu=v))
        f.update([("host","machine",points,"cpu",90)],i*2)
        if 7<=i<12:
            assert not f.active and f.outlooks[0]["state"]=="quiet"
    watch, = f.active.values()
    assert watch["id"]!=f.history[0]["id"] and watch["imminent_since"]==14
    assert watch["proposal"]["created"]==watch["published"]==24
    assert not f.history[0].get("proposal")
