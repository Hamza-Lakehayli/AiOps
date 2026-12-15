import json
import os
from threading import Event
from time import monotonic,sleep,time

from fastapi.testclient import TestClient
import pytest

from ops86.server import create_app
from ops92.replay import replay


def app_for_test(tmp_path):
    return create_app(tmp_path,18920,collect=False,transport="kafka",advisor="nvidia")


@pytest.mark.skipif(os.getenv("AIOPS_REAL_KAFKA")!="1",reason="Dedicated Kafka fixture required")
def test_stalled_advisor_and_archive_do_not_gate_live_detection(tmp_path,monkeypatch):
    app = app_for_test(tmp_path)
    m = app.state.monitor
    started,blocked,release = Event(),Event(),Event()
    original = m.stream.archive.append
    def slow(case):
        started.set()
        release.wait(15)
        return dict(case["investigation"],status="local")
    def pause(row):
        blocked.set()
        release.wait(15)
        return original(row)
    monkeypatch.setattr(m.stream.archive,"append",pause)
    monkeypatch.setattr("ops86.monitor.prioritize",slow)
    with TestClient(app,base_url="http://127.0.0.1:18920",headers={"X-AiOps":"live"}) as client:
        try:
            source = m.apps["aiops"]
            def send(i,status):
                assert m.ingest(source,dict(namespace=source.policy["namespace"],service="http",version="v1",
                                 id=str(i),at=time(),duration_ms=2,status=status))["status"]=="queued"
            send(1,503)
            send(2,503)
            assert started.wait(12) and blocked.wait(5)
            send(3,200)
            send(4,200)
            send(5,200)
            deadline = monotonic()+8
            while m.stream.box.status()["pending"] and monotonic()<deadline:
                sleep(.05)
            view = client.get("/api/live").json()
            assert view["transport"]=="kafka" and view["delivery"]["pending"]==0
            case, = view["incidents"]
            assert case["resolved"] and not case["authority"]
            assert not m.stream.archive.read(source.policy)["records"]
        finally:
            release.set()
        deadline = monotonic()+5
        while len(m.stream.archive.read(source.policy)["records"])<5 and monotonic()<deadline:
            sleep(.05)
        assert len(replay(source.policy,m.stream.archive)["observations"])==5
        assert len(m.incidents)==1


def test_late_and_forged_records_never_change_live_state(tmp_path):
    from unittest.mock import Mock
    from ops92.outbox import encode
    from ops92.stream import key
    m = app_for_test(tmp_path).state.monitor
    stream,source = m.stream,m.apps["aiops"]
    now = time()
    for i in range(2):
        m.ingest(source,dict(namespace=source.policy["namespace"],service="http",version="v1",
                             id=str(i),at=now,status=503,duration_ms=3))
    m.clock = lambda:now+60
    stream.archive.clock = m.clock
    for row in stream.box.rows():
        data = json.loads(row["payload"])
        message = Mock()
        message.key.return_value=key(data)
        wire = dict(owner=stream.box.owner,seq=row["seq"],data=data)
        message.value.return_value=encode(dict(wire,data=dict(data,at=now+60)))
        stream.apply(message)
        message.value.return_value=encode(wire)
        stream.archive_one(message)
        stream.apply(message)
    assert not source.samples and not m.incidents
    assert stream.box.status()["states"]=={"quarantined":2}
    assert len(replay(source.policy,stream.archive)["incidents"])==1


def test_unprocessed_data_blocks_approval_and_removal(tmp_path):
    from .test_stream import event,msg,workspace
    m = workspace(tmp_path)
    for i in range(2):
        m.ingest(m.apps["demo"],event(i))
    for row in m.stream.box.rows():
        m.stream.apply(msg(m.stream,row))
    item, = m.incidents.values()
    assert m.review_state(item,time())["eligible"]
    m.ingest(m.apps["demo"],event(3))
    assert not m.review_state(item,time())["eligible"]
    with pytest.raises(ValueError):
        m.decide(item["id"],"approved")
    assert m.decide(item["id"],"declined")["state"]=="declined"
