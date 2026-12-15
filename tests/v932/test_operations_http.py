from base64 import b64encode
import json
import os
from time import time,time_ns,monotonic,sleep

from fastapi.testclient import TestClient
import pytest

from ops86.server import create_app
from ops92.replay import replay


NS = "trial/lab/web/demo"
URL = "http://127.0.0.1:18932"


def workspace(home,mode="direct",rule="Error rate must not exceed 5%."):
    app = create_app(home,18932,collect=False,transport=mode)
    m = app.state.monitor
    client = TestClient(app,base_url=URL,headers={"X-AiOps":"live"})
    if "demo" not in m.apps:
        spec = dict(openapi="3.0.3",info=dict(title="Store API",version="2026"),
                    paths={"/catalog":{"get":{}},"/checkout":{"post":{},"get":{}}})
        files = {"store.json":json.dumps(spec),"guide.md":"Service store v1\n"+rule}
        client.post("/api/apps",json=dict(key="demo",name="Store",namespace=NS,service="store",
            release="v1",documents={k:b64encode(v.encode()).decode() for k,v in files.items()})).raise_for_status()
    return client,m


def batch(rows):
    start = time_ns()-14_000_000_000
    attrs = lambda items:[dict(key=k,value=dict(stringValue=v)) for k,v in items.items()]
    spans = []
    for i,checkout,failed in rows:
        end = start+i*20_000_000
        fields = attrs({"http.route":"/checkout" if checkout else "/catalog",
                        "http.request.method":"POST" if checkout else "GET"})
        fields.append(dict(key="http.response.status_code",value=dict(intValue=str(503 if failed else 200))))
        spans.append(dict(kind=2,name="private-path",traceId=f"{i:032x}",spanId=f"{i:016x}",
                          startTimeUnixNano=str(end-10_000_000),endTimeUnixNano=str(end),attributes=fields))
    resource = dict(attributes=attrs({"service.name":"store","service.version":"v1","service.namespace":NS}))
    return dict(resourceSpans=[dict(resource=resource,scopeSpans=[dict(spans=spans)])])


def event(i,**kw):
    return {**dict(id=str(i),at=time(),namespace=NS,service="store",version="v1",status=200,
                   duration_ms=20,method="POST",route="/checkout"),**kw}


@pytest.mark.parametrize("pattern",["spread","cluster","healthy"])
def test_mixed_traffic(tmp_path,pattern):
    c,m = workspace(tmp_path)
    with c:
        for offset in range(0,600,100):
            rows = []
            for i in range(offset+1,offset+101):
                checkout = 401<=i<=420 if pattern=="cluster" else i%30==0
                rows.append((i,checkout,checkout and pattern!="healthy"))
            assert c.post("/api/apps/demo/v1/traces",json=batch(rows)).json()=={}
        assert len(m.apps["demo"].samples)==600
        if pattern=="healthy":
            assert not m.incidents
            return
        case, = m.incidents.values()
        assert case["operation"]=="POST /checkout" and not case["resolved"]
        assert next(a for a in m.snapshot()["apps"] if a["key"]=="demo")["services"][0]["status"]=="error"
        assert not case["authority"] and case["reason"]=="HTTP 503"
        for i in range(3):
            m.ingest(m.apps["demo"],event(i))
            assert bool(case["resolved"])==(i==2)


def test_restart_unknowns_and_conflicts(tmp_path):
    c,m = workspace(tmp_path,rule="Request timeout: 500 ms")
    with c:
        for i in range(2):
            first = event(i,duration_ms=550)
            m.ingest(m.apps["demo"],first)
            assert m.ingest(m.apps["demo"],first)["reason"]=="duplicate"
            assert m.ingest(m.apps["demo"],dict(first,method="GET"))["reason"]=="id_conflict"
        case, = m.incidents.values()
        assert case["reason"]=="timeout"
    c,m = workspace(tmp_path)
    with c:
        app = m.apps["demo"]
        for params in (dict(method="GET"),dict(route="/checkout/private"),dict(status=404),
                       dict(exclude=["synthetic"]),dict(route=None),dict(at=case["confirmed_at"]-1)):
            for i in range(3):
                m.ingest(app,event(len(app.samples)+10,**params))
        assert len(m.active)==1 and "private" not in str(m.snapshot())
        for i in range(3):
            m.ingest(app,event(100+i))
        assert not m.active
        old, = m.history("demo",uid=case["id"])["cases"]
        assert old["operation"]=="POST /checkout" and old["resolved"]


def test_parallel_methods_and_service_rate_are_independent(tmp_path):
    c,m = workspace(tmp_path)
    with c:
        app = m.apps["demo"]
        for i in range(22):
            m.ingest(app,event(i,method="GET" if i%2 else "POST",status=503))
        cases = {item.get("operation"):item for item in m.active.values()}
        assert set(cases)=={None,"GET /checkout","POST /checkout"}
        assert cases[None]["reason"]=="error_rate"
        for i in range(22,25):
            m.ingest(app,event(i))
        assert cases["POST /checkout"]["resolved"]
        assert not cases["GET /checkout"]["resolved"] and not cases[None]["resolved"]


@pytest.mark.skipif(os.getenv("AIOPS_REAL_KAFKA")!="1",reason="Dedicated broker required")
def test_kafka_and_isolated_replay(tmp_path):
    c,m = workspace(tmp_path,"kafka")
    with c:
        rows = [(1,True,True),(2,False,False),(3,True,True)]
        assert c.post("/api/apps/demo/v1/traces",json=batch(rows)).json()=={}
        policy = m.apps["demo"].policy
        deadline = monotonic()+20
        while monotonic()<deadline and (m.stream.box.status()["pending"] or
                len(m.stream.archive.read(policy)["records"])<3):
            sleep(.1)
        case, = m.active.values()
        assert all(b"/checkout" not in r["payload"] and b"private-path" not in r["payload"]
                   for r in m.stream.box.rows())
        old, = replay(policy,m.stream.archive)["incidents"]
        assert old["operation"]==case["operation"]=="POST /checkout"
        assert old["operation_id"]==case["operation_id"] and not case["resolved"]
