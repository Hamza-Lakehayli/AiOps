import base64
from copy import deepcopy
import json
from time import time_ns

from fastapi.testclient import TestClient
import pytest

from lab87.study import DOC, NAMESPACE, payload
from ops84.policy import load, save
from ops86.server import create_app
from ops87.onboard import compile_documents
from ops87.otel import normalize
from ops87.signals import diagnose, persistence


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path, collect=False)
    with TestClient(app, base_url="http://127.0.0.1:8790", headers={"X-AiOps":"live"}) as web:
        config = dict(name="Catalogue", key="catalog", namespace=NAMESPACE, discover=True,
                      documents={DOC.name:base64.b64encode(DOC.read_bytes()).decode()})
        response = web.post("/api/apps", json=config)
        assert response.status_code == 200, response.text
        yield web


def packet(offset=0, wait=230):
    end = time_ns()-1_000_000-offset
    return payload(dict(start=end-450_000_000, end=end, status=200, wait=wait), True)


def test_prose_preserves_original_document_and_does_not_guess(tmp_path):
    path = tmp_path/"service.md"
    path.write_text("## Search API (v2.1)\nThe request timeout is 1.5 seconds.\nIt contacts products.\n"
                    "Service products v1\nLe délai de requête est fixé à 800 ms.\n"
                    "It does not call search.\nP95 latency usually around 2 seconds.", encoding="utf8")
    p = compile_documents([path], NAMESPACE)
    assert p["nodes"]["search"]["version"] == "v2.1" and len(p["edges"]) == 1
    assert [c["threshold"] for c in p["checks"]] == [1500,800]
    assert p["references"][p["checks"][0]["refs"][0]]["statement"] == "The request timeout is 1.5 seconds."
    assert p["gaps"][0]["reason"] == "unparsed"
    save(p,tmp_path/"contract.json")
    assert load(tmp_path/"contract.json") == p
    path.write_text("Service search v3\nRequest timeout: 1 s\nThe request timeout is 500 milliseconds.")
    with pytest.raises(ValueError):
        compile_documents([path], NAMESPACE)


def test_trace_wait_dedup_and_raw_data_boundaries(client):
    route = "/api/apps/catalog/v1/traces"
    body = packet(10_000_000)
    span = body["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    span["name"] = "private-operation"
    assert client.post(route,json=body).json() == {}
    assert client.post(route,json=body).json()["partialSuccess"]["rejectedSpans"] == "1"
    assert not client.get("/api/live").json()["incidents"]
    assert client.post(route,json=packet()).json() == {}
    case, = client.get("/api/live").json()["incidents"]
    item = client.get("/api/incidents/"+case["id"]).json()
    diagnostic = item["evidence"]["database"]
    assert diagnostic["mechanism"] == "relation_lock" and diagnostic["lock_wait_ms"] == 230
    assert diagnostic["document"] in item["evidence"]["citations"]
    assert item["analysis"]["choices"][0] == "lock"
    for secret in (span["name"],span["spanId"],span["traceId"]):
        assert secret not in json.dumps(item) + client.get("/api/live").text


def test_wrong_release_or_scope_refuses_whole_batch_before_mutation(client):
    for field in ("service.namespace","service.name","service.version"):
        item = packet()
        other = deepcopy(item["resourceSpans"][0])
        next(a for a in other["resource"]["attributes"] if a["key"]==field)["value"]["stringValue"]="other"
        item["resourceSpans"].append(other)
        assert client.post("/api/apps/catalog/v1/traces", json=item).status_code == 422
    for body in (packet(32_000_000_000), packet(wait=999),packet(wait=-1)):
        assert client.post("/api/apps/catalog/v1/traces", json=body).status_code == 422
    assert not client.get("/api/apps/catalog").json()["samples"]


def test_same_request_log_cannot_confirm_a_slow_span(client):
    base = "/api/apps/catalog/v1/"
    body = packet()
    resource = body["resourceSpans"][0]
    span = resource["scopeSpans"][0]["spans"][0]
    assert client.post(base+"traces",json=body).json() == {}
    log = dict(timeUnixNano=str(time_ns()),traceId=span["traceId"],body=dict(stringValue="INFO completed"))
    logs = dict(resourceLogs=[dict(resource=resource["resource"],scopeLogs=[dict(logRecords=[log])])])
    assert client.post(base+"logs",json=logs).json() == {}
    assert not client.get("/api/live").json()["incidents"]
    assert client.post(base+"traces",json=packet()).json() == {}
    case, = client.get("/api/live").json()["incidents"]
    detail = client.get("/api/incidents/"+case["id"]).json()
    assert detail["evidence"]["database"]["mechanism"] == "relation_lock"


def test_compose_startup_is_not_an_observed_call_and_operations_keep_provenance(tmp_path):
    compose = tmp_path/"compose.json"
    compose.write_text(json.dumps({"services":{"api":{"image":"example:v1","depends_on":["backend"]},
                                                "backend":{"image":"backend:v2"}}}))
    spec = tmp_path/"api.json"
    spec.write_text(json.dumps({"openapi":"3.0.1","info":{"title":"api","version":"v1"},
                                "paths":{"/items":{"get":{"summary":"List items."}}}}))
    doc = tmp_path/"limits.md"
    doc.write_text("The api service runs version v1. The request timeout is 400 ms.")
    policy = compile_documents([compose,spec,doc],NAMESPACE)
    hint, = policy["dependency_hints"]
    assert not policy["edges"] and hint["target"] == "backend"
    assert policy["references"][hint["ref"]]["locator"] == "services.api.depends_on"
    operation, = policy["endpoints"]
    assert operation["operation"] == "GET /items" and operation["node"] == "api"
    assert policy["references"][operation["ref"]]["file"] == "api.json"


def test_discovery_reversed_delivery_expires_and_trace_mismatch_does_not_join(client):
    route = "/api/apps/catalog/v1/traces"
    child = packet(wait=None)
    span = child["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    span["parentSpanId"] = "1"*16
    parent = deepcopy(child)
    root = parent["resourceSpans"][0]
    for attr in root["resource"]["attributes"]:
        if attr["key"] == "service.name":
            attr["value"]["stringValue"] = "storefront"
        if attr["key"] == "service.version":
            attr["value"]["stringValue"] = "v1"
    parent_span = root["scopeSpans"][0]["spans"][0]
    parent_span.update(spanId="1"*16, parentSpanId="", traceId="f"*32)
    for batch in (child,parent):
        assert client.post(route,json=batch).json() == {}
    app = client.app.state.monitor.apps["catalog"]
    assert not client.get("/api/apps/catalog").json()["topology"]["links"]
    parent_span["traceId"] = span["traceId"]
    assert client.post(route,json=parent).json() == {}
    link, = client.get("/api/apps/catalog").json()["topology"]["links"]
    assert link == dict(source="storefront",target="catalog",count=1,status="corroborated")
    parent_span["endTimeUnixNano"] = str(int(parent_span["endTimeUnixNano"])-1)
    assert client.post(route,json=parent).status_code == 422
    assert app.graph.snapshot(app.policy,time_ns()/1e9+301)["links"] == []


def test_log_masking_and_gauge_units(client):
    resource = packet()["resourceSpans"][0]["resource"]
    ts = str(time_ns())
    log = dict(resourceLogs=[dict(resource=resource,scopeLogs=[dict(logRecords=[
        dict(timeUnixNano=ts,body=dict(stringValue="INFO user private-address@invalid completed"))])])])
    assert client.post("/api/apps/catalog/v1/logs",json=log).json() == {}
    assert "private-address" not in client.get("/api/live").text
    metric = dict(name="process.cpu.utilization", unit="1",
                  gauge=dict(dataPoints=[dict(timeUnixNano=ts,asDouble=.82)]))
    body = dict(resourceMetrics=[dict(resource=resource,scopeMetrics=[dict(metrics=[metric])])])
    assert client.post("/api/apps/catalog/v1/metrics",json=body).json() == {}
    assert client.get("/api/apps/catalog").json()["samples"][-1]["cpu_ratio"] == .82
    metric["unit"] = "%"
    assert client.post("/api/apps/catalog/v1/metrics",json=body).status_code == 422


def test_no_lock_inference_or_continuity_across_blind_windows():
    policy = compile_documents([DOC],NAMESPACE)
    (event,_,wait), = normalize(policy,"traces",packet(wait=None),time_ns()/1e9)
    assert not diagnose(policy,event,dict(trigger="ref"),wait)["mechanism"]
    def item(t,group="api:1:low",excluded=False):
        return dict(window=dict(start=t,end=t+60,group=group,exclusions=["gap"] if excluded else []),
                    comparison=dict(ready=True,deviations=["duration_ms"],novelty={"templates":[]}))
    assert persistence(item(60),item(0))["advisory"]
    for prior in (None,item(0,excluded=True),item(0,"api:1:high"),item(-60)):
        assert not persistence(item(60),prior)["advisory"]


def test_heldout_driver_runs_in_temporary_workspaces(monkeypatch):
    from lab87 import study
    monkeypatch.setattr(study, "APPS", {"dispatch":None})
    monkeypatch.setattr(study, "range", lambda n:range(1) if n == 20 else range(n), raising=False)
    scores = study.behavioural()["dispatch"]
    assert scores["slow"]["episodes"] == 1 and scores["gap"]["excluded"] == 1
