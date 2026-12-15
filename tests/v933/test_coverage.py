from base64 import b64encode
import json
from time import time

from fastapi.testclient import TestClient
import pytest

from ops86.server import create_app
from ops933.coverage import coverage


@pytest.fixture
def workspace(tmp_path):
    app = create_app(tmp_path,18933,collect=False)
    with TestClient(app,base_url="http://127.0.0.1:18933",headers={"X-AiOps":"live"}) as client:
        setup(client,"store")
        yield client,app.state.monitor


def setup(client,key):
    spec = dict(openapi="3.0.3",info=dict(title="Store API",version="2026"),
                paths={"/catalog":{"get":{}},"/checkout":{"post":{"x-aiops-critical":True}}})
    client.post("/api/apps",json=dict(key=key,name="Boutique",namespace="test/lab/web/"+key,
        service="orders",release="v3",timeout_ms=500,url="http://127.0.0.1:18933/health/live",
        documents={"api.json":b64encode(json.dumps(spec).encode()).decode()})).raise_for_status()


def send(m,idx,**changes):
    event = dict(namespace="test/lab/web/store",service="orders",version="v3",method="POST",
                 route="/checkout",status=503,duration_ms=90,id=str(idx),at=time())
    event.update(changes)
    assert m.ingest(m.apps["store"],event)["status"]!="rejected"


def test_partial_stale_unassigned_and_excluded(workspace):
    c,m = workspace
    path = "/api/apps/store/coverage"
    rows = c.get(path).json()["operations"]
    assert rows[0]["critical"] and all(r["state"]=="missing" for r in rows)
    send(m,1,exclude=["synthetic"])
    send(m,2,route="/checkout/secret",status=200)
    report = c.get(path).json()
    assert report["excluded"]==report["unattributed"]==1 and report["operations"]==rows
    assert "secret" not in str(report)
    send(m,3)
    assert c.get(path).json()["operations"][0]["state"]=="sparse"
    send(m,4)
    row = c.get(path).json()["operations"][0]
    assert row["incident"] in m.incidents and row["complete"]==2 and row["timeout_ms"]==500
    stale = coverage(m.apps["store"],m.active.values(),time()+61)["operations"][0]
    assert stale["incident"] and stale["state"]=="stale" and not stale["count"]
    send(m,5,method="GET",route="/catalog",status=200)
    m.ingest(m.apps["store"],dict(namespace="test/lab/web/store",service="orders",version="v3",
             method="GET",route="/catalog",id="6",status=200,at=time()))
    assert c.get(path).json()["operations"][1]["state"]=="partial"


def test_simulation_no_live_effect_or_network(workspace,monkeypatch):
    c,m = workspace
    setup(c,"other")
    def forbidden(*args,**kwargs):
        pytest.fail("Real probe called")
    monkeypatch.setattr("ops931.profiles.probe",forbidden)
    send(m,1)
    send(m,2)
    app = m.apps["store"]
    def state():
        return json.dumps([m.snapshot()["incidents"],m.history("store")["cases"],list(app.samples),
                           app.learner.journal.inspect(),m.forecasts.history and list(m.forecasts.history) or [],
                           list(m.logs)],sort_keys=True)
    before = state()
    row = c.get("/api/apps/store/coverage").json()["operations"][0]
    body = dict(operation_id=row["operation_id"])
    path = "/api/apps/store/simulate"
    assert c.post("/api/apps/other/simulate",json=body).status_code==422
    assert c.post(path,json=dict(body,url="http://localhost:18933/")).status_code==422
    result = c.post(path,json=body).raise_for_status().json()
    assert result["synthetic"] and not result["authority"]
    assert len(result["results"])==7 and all(r["passed"] for r in result["results"])
    assert state()==before


def test_simulator_reports_regression_instead_of_assuming_success(workspace,monkeypatch):
    c,m = workspace
    monkeypatch.setattr("ops86.monitor.observe",lambda *args:None)
    row = c.get("/api/apps/store/coverage").json()["operations"][0]
    result = c.post("/api/apps/store/simulate",json=dict(operation_id=row["operation_id"])).json()
    failed = {r["scenario"] for r in result["results"] if not r["passed"]}
    assert failed=={"outage","unassigned","gap","timeout"}
    assert not m.incidents
