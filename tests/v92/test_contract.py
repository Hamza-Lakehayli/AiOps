import json
from pathlib import Path

import pytest

from ops84.policy import compile_policy
from ops84.stream import Monitor as Reference
from ops86.monitor import Monitor
from ops92.envelope import prepare


def setup(home):
    policy = compile_policy([Path("knowledge/cold-start/dispatch.md")],"company/lab/dev/dispatch")
    monitor = Monitor(home,18920)
    monitor.register("dispatch","Dispatch",None,policy)
    app = monitor.apps["dispatch"]
    event = dict(namespace=policy["namespace"],service="routing",version="v3",at=monitor.clock(),
                 id="private-id",trace="private-trace",message="ERROR DB_ACQUIRE_TIMEOUT secret=password",
                 db_used=24,db_wait_ms=1430,exclude=["synthetic"])
    return monitor,app,event


def test_scoped_ids_and_masked_retries(tmp_path):
    m,a,e = setup(tmp_path)
    data = prepare(a.policy,e,None,None,e["at"])
    retry = prepare(a.policy,e,None,None,e["at"]+2)
    assert data["source_id"]==retry["source_id"] and data["digest"]==retry["digest"]
    assert data["at"]==retry["at"] and data["received_at"]!=retry["received_at"]
    assert data["kind"]=="logs" and data["code"]=="DB_ACQUIRE_TIMEOUT"
    assert not any(s in json.dumps(data) for s in ("private","password","secret="))
    original = Reference(a.policy).ingest({k:v for k,v in e.items() if k!="exclude"},e["at"])
    first = m.ingest(a,e)
    for key in ("status","possible_mechanism","citations","missing","namespace"):
        assert first[key]==original[key]
    assert m.ingest(a,e)["reason"]=="duplicate"
    assert m.ingest(a,dict(e,db_used=25))["reason"]=="id_conflict"
    assert m.ingest(a,dict(e,exclude=[]))["reason"]=="id_conflict"
    assert not m.active
    m.ingest(a,dict(e,id="second"))
    case, = m.active.values()
    assert case["reason"]=="pool_pressure" and not case["authority"]
    assert "private" not in json.dumps(case)


@pytest.mark.parametrize("updates",[
    dict(namespace="elsewhere"),dict(version="v4"),dict(service="unknown"),dict(kind="unrecognized"),
    dict(kind="business"),dict(unit="minutes"),dict(cpu_ratio=50),dict(at=0),dict(exclude=["untrusted"]),
])
def test_refusals_leave_no_decisions_or_samples(tmp_path,updates):
    m,a,e = setup(tmp_path)
    assert m.ingest(a,dict(e,**updates))["status"]=="rejected"
    assert not a.samples and not m.incidents
