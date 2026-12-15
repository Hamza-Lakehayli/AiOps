from pathlib import Path
import re
from time import time

from fastapi.testclient import TestClient
import pytest

from ops84.policy import compile_policy
from ops86.server import create_app
from ops92.metrics import vector


def sample(**labels):
    metric = dict(__name__="db_pool_wait_seconds",service="routing",namespace="company/lab/dev/dispatch",
                  unit="seconds",version="v3",instance="private-host")
    metric.update(labels)
    return dict(status="success",data=dict(resultType="vector",result=[dict(metric=metric,value=[time(),"1.3"])]))


@pytest.fixture
def demo(tmp_path):
    app = create_app(tmp_path,collect=False,prometheus=["demo"])
    monitor = app.state.monitor
    policy = compile_policy([Path("knowledge/cold-start/dispatch.md")],"company/lab/dev/dispatch")
    monitor.register("demo","private-name",None,policy)
    with TestClient(app,base_url="http://127.0.0.1:8790",headers={"X-AiOps":"live"}) as client:
        yield client,monitor


def test_explicit_import_and_identifier_free_scrape(demo):
    client,m = demo
    body = sample()
    assert client.post("/api/apps/aiops/prometheus",json=body).status_code==403
    route = "/api/apps/demo/prometheus"
    client.post(route,json=body).raise_for_status()
    app = m.apps["demo"]
    expected = vector(app.policy,body,time())[0]
    assert app.samples[-1]["fields"]=={"db_wait_ms":1300}
    assert m.ingest(app,expected)["reason"]=="duplicate"
    m.metrics.advisor({"status":"timeout"})
    data = client.get("/metrics").text
    assert 'signal="metrics",status="accepted"} 1' in data and 'status="duplicate"} 1' in data
    assert "aiops_advisor_fallbacks_total 1" in data
    assert all(s not in data for s in ("private","routing","dispatch","company","demo","v3"))
    for line in data.splitlines():
        if not line.startswith("#"):
            assert re.fullmatch(r'aiops_[a-z_]+(?:\{[a-z="_,]+\})? [0-9.eE+-]+',line)
    assert len(app.samples)==1


@pytest.mark.parametrize("label",[
    dict(__name__="aiops_queue_depth"),dict(version="v2"),dict(unit="ms"),dict(namespace="other"),
])
def test_vector_must_be_unique_fresh_and_authorized(demo,label):
    client,m = demo
    wrong = sample(**label)
    duplicate = sample()
    duplicate["data"]["result"]*=2
    stale = sample()
    stale["data"]["result"][0]["value"][0]-=31
    for body in (wrong,duplicate,stale):
        assert client.post("/api/apps/demo/prometheus",json=body).status_code==422
    assert not m.incidents and not m.apps["demo"].samples
