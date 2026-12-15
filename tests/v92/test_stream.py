import json
import os
from pathlib import Path
from time import time
from unittest.mock import Mock

import pytest

from ops84.policy import compile_policy
from ops86.monitor import Monitor
from ops92.outbox import encode
from ops92.stream import connect,key


def workspace(home,mode="kafka"):
    m = Monitor(home,18920,transport=mode)
    if "demo" not in m.apps:
        p = compile_policy([Path("knowledge/cold-start/dispatch.md")],"company/lab/dev/dispatch")
        m.register("demo","Demo",None,p)
    return m


def event(i):
    return dict(namespace="company/lab/dev/dispatch",service="routing",version="v3",id=str(i),at=time(),
                db_used=24,db_wait_ms=1250,trace="private-trace",message="ERROR DB_ACQUIRE_TIMEOUT secret-token")


def msg(stream,row):
    data = json.loads(row["payload"])
    message = Mock()
    message.value.return_value=encode(dict(owner=stream.box.owner,seq=row["seq"],data=data))
    message.key.return_value=key(data)
    message.error.return_value=None
    return message


def test_restart_after_projection_before_offset_commit(tmp_path):
    m = workspace(tmp_path)
    for i in range(2):
        assert m.ingest(m.apps["demo"],event(i))["status"]=="queued"
    rows = m.stream.box.rows()
    for row in rows:
        m.stream.apply(msg(m.stream,row))
    case, = m.incidents.values()
    restored = workspace(tmp_path)
    for row in rows:
        restored.stream.apply(msg(restored.stream,row))
    assert list(restored.incidents)==[case["id"]] and not restored.confirmations
    assert restored.stream.box.status()["states"]=={"processed":2}
    assert not restored.apps["demo"].samples


@pytest.mark.skipif(os.getenv("AIOPS_REAL_KAFKA")!="1",reason="Dedicated Kafka fixture required")
def test_real_broker_parity_and_duplicate(tmp_path):
    direct = workspace(tmp_path/"direct","direct")
    m = workspace(tmp_path/"stream")
    s = m.stream
    producer = connect("relay",s.box.owner)
    consumer = connect("analysis",s.box.owner)
    try:
        for i in range(2):
            e = event(i)
            expected = direct.ingest(direct.apps["demo"],e)
            assert m.ingest(m.apps["demo"],e)["status"]=="queued"
            assert m.ingest(m.apps["demo"],e)["reason"]=="duplicate"
            assert m.ingest(m.apps["demo"],dict(e,db_used=100))["reason"]=="id_conflict"
            assert expected["status"]=="suspected"
        assert not m.incidents and s.relay(producer)==2
        deadline = time()+15
        while s.box.status()["pending"] and time()<deadline:
            s.consume(consumer,s.apply)
        assert not s.box.status()["pending"]
        control, = direct.incidents.values()
        trial, = m.incidents.values()
        for k in ("reason","trace","service","authority"):
            assert control[k]==trial[k]
        assert control["evidence"]["citations"]==trial["evidence"]["citations"]
        assert control["inquiry"]["candidates"]==trial["inquiry"]["candidates"]
        assert all(b"private-trace" not in row["payload"] and b"secret-token" not in row["payload"]
                   for row in s.box.rows())
    finally:
        consumer.close()
