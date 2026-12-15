from contextlib import closing
from copy import deepcopy
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from ops84.policy import compile_policy
from ops86.server import create_app
from ops93 import history


def register(m,key):
    policy = compile_policy([Path("knowledge/cold-start/dispatch.md")],"company/lab/dev/"+key)
    m.register(key,key,None,policy)
    m.apps[key].learner.clock = m.clock


def send(m,i,bad=True):
    app = m.apps["alpha"]
    m.ingest(app,dict(id=str(i),at=m.clock(),namespace=app.policy["namespace"],service="routing",
                      version="v3",db_used=24 if bad else 1,db_wait_ms=1250 if bad else 3,
                      duration_ms=10,cpu_ratio=.2,trace="private-trace",
                      **({"message":"INFO private-value"} if bad else {})))


def test_as_of_facts_survive_restart_without_reactivating_review(tmp_path):
    now = 1000.
    m = history.HistoryMonitor(tmp_path,18930,lambda:now)
    register(m,"alpha")
    register(m,"beta")
    for i in range(20):
        now = 980.+i
        send(m,i+10,False)
    now = 1000.
    send(m,1)
    now += 1
    send(m,2)
    case, = m.incidents.values()
    uid = case["id"]
    first, = m.history("alpha")["cases"]
    assert first["review"]=="pending" and first["measurements"] and first["citations"]
    assert first["trigger"]==case["evidence"]["trigger"] and first["version"]=="v3"
    assert not m.history("alpha",1000)["cases"] and not m.history("beta",uid=uid)["cases"]
    now += 1
    m.decide(uid,"declined")
    m.remember(uid,None,dict(text="private-operator-text"))
    for i in range(3,6):
        now += 1
        send(m,i,False)
    assert case["resolved"]==now
    m = history.HistoryMonitor(tmp_path,18930,lambda:now)
    before = deepcopy(m.snapshot())
    assert m.history("alpha",1001,uid)["cases"]==[first]
    assert m.history("alpha",1002,uid)["cases"][0]["review"]=="declined"
    assert m.history("alpha",1003,uid)["cases"][0]["contradicted"]
    latest, = m.history("alpha")["cases"]
    assert latest["resolved"]==now and not latest["authority"]
    assert m.snapshot()==before and not m.confirmations
    with closing(sqlite3.connect(m.db)) as db:
        assert "private" not in str(db.execute("SELECT body FROM history").fetchall())
        assert history.read(db,"alpha","another-release",now,now)["missing"]
    m.remove("alpha")
    register(m,"alpha")
    assert m.history("alpha")["missing"]


def test_expiry_eviction_and_transaction_failure(tmp_path,monkeypatch):
    monkeypatch.setattr(history,"LIMIT",1)
    now = 1000.
    m = history.HistoryMonitor(tmp_path,18930,lambda:now)
    register(m,"alpha")
    send(m,1)
    send(m,2)
    case, = m.incidents.values()
    now += 1
    m.decide(case["id"],"declined")
    assert m.history("alpha",1000)["truncated"] and m.history("alpha",1000)["missing"]
    with closing(sqlite3.connect(m.db)) as db,db:
        db.execute("CREATE TRIGGER fault BEFORE INSERT ON history BEGIN SELECT RAISE(ABORT,'full'); END")
        with pytest.raises(sqlite3.IntegrityError):
            m.persist(dict(case,contradicted=True))
        assert "contradicted" not in db.execute("SELECT body FROM cases").fetchone()[0]
    now += history.RETENTION+1
    assert m.history("alpha")["missing"]
    restored = history.HistoryMonitor(tmp_path,18930,lambda:now)
    assert restored.history("alpha")["truncated"]
    with closing(sqlite3.connect(m.db)) as db:
        assert not db.execute("SELECT 1 FROM history").fetchall()


def test_local_read_only_history_endpoint(tmp_path):
    app = create_app(tmp_path,18930,collect=False)
    m = app.state.monitor
    register(m,"alpha")
    send(m,1)
    send(m,2)
    path = "/api/apps/alpha/history"
    with TestClient(app,base_url="http://127.0.0.1:18930") as client:
        assert client.get(path).status_code==403
        client.headers.update({"X-AiOps":"live"})
        record, = client.get(path).json()["cases"]
        assert record["resolved"] is None and not record["authority"]
        for value in ("nan","inf","-1",str(m.clock()+100)):
            assert client.get(path,params={"until":value}).status_code==422
        assert client.get(path,params={"uid":"other"}).json()["missing"]
