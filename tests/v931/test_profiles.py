from base64 import b64encode
from contextlib import contextmanager
import json
from time import time

from fastapi.testclient import TestClient
import pytest

from ops86.server import create_app


def encoded(text):
    return b64encode(text.encode()).decode()


def registration(**changes):
    spec = dict(openapi="3.0.3",info=dict(title="Orders API",version="2026.1"),
                servers=[dict(url="https://example.invalid/private")],
                paths={"/orders/{id}":{"get":dict(description="private-body")},"/orders":{"post":{}}})
    data = dict(key="store",name="Boutique",namespace="org/lab/web/store",discover=True,
                documents={"orders.json":encoded(json.dumps(spec))})
    return {**data,**changes}


@contextmanager
def session(home):
    app = create_app(home,18931,collect=False)
    with TestClient(app,base_url="http://127.0.0.1:18931",headers={"X-AiOps":"live"}) as client:
        yield client,app.state.monitor


def test_sparse_draft_resume_and_revision_lock(tmp_path):
    data = registration()
    with session(tmp_path) as (c,m):
        preview = c.post("/api/preview",json=data).json()
        assert not preview["nodes"] and len(preview["api_document"]["operations"])==2
        assert c.post("/api/apps",json=data).status_code==422
        saved = c.post("/api/drafts",json=data).json()
        assert saved["status"]=="draft" and "store" not in m.apps
        assert c.post("/api/apps/store/events",json={}).status_code==404
        assert b"private" not in m.db.read_bytes()
    with session(tmp_path) as (c,m):
        draft, = c.get("/api/live").json()["drafts"]
        assert draft["revision"]==saved["revision"]
        assert c.post("/api/drafts",json=data).status_code==409
        assert c.delete("/api/drafts/store?revision=old").status_code==409
        draft.update(service="orders",release="v4",api_version="v2",timeout_ms=500)
        result = c.post("/api/apps",json=draft).raise_for_status().json()
        assert not c.get("/api/live").json()["drafts"]
        p = result["policy"]
        assert p["nodes"]["orders"]["version"]=="v4"
        assert p["api_document"]["document_version"]=="2026.1" and p["api_document"]["api_version"]=="v2"
        assert len(p["endpoints"])==2
        assert c.post("/api/apps",json=draft).status_code==409
        event = dict(namespace=data["namespace"],service="orders",version="v4",at=time(),duration_ms=750,id="1")
        assert c.post("/api/apps/store/events",json=dict(event,version="2026.1")).status_code==422
        for i in range(2):
            assert c.post("/api/apps/store/events",json=dict(event,id=str(i))).status_code==200
        assert len(m.incidents)==1


def test_companion_is_independent_of_customer_samples(tmp_path,monkeypatch):
    calls = []
    def sample(url,client):
        calls.append(url)
        return 200,10,None
    monkeypatch.setattr("ops931.profiles.probe",sample)
    data = registration(service="orders",release="v4",url="http://localhost:8080/health",timeout_ms=500)
    with session(tmp_path) as (c,m):
        assert c.post("/api/preview",json=data).status_code==200
        assert c.post("/api/apps",json=data).status_code==200
        assert not calls
    with session(tmp_path) as (c,m):
        app = m.apps["store"]
        for i in range(2):
            m.ingest(app,dict(namespace=data["namespace"],service="orders",version="v4",
                              duration_ms=700,id=str(i),at=time()))
        for _ in range(3):
            m.sample_app(app)
        item = next(a for a in m.snapshot()["apps"] if a["key"]=="store")
        assert item["health"]["state"]=="ok" and item["count"]==2
        assert ("store","orders") in m.active and calls==["http://127.0.0.1:8080/health"]*3
        app.close()


@pytest.mark.parametrize("url",["https://example.com/health","http://127.0.0.1:8080/x?secret=yes",
                               "http://user:pass@localhost:8000/health"])
def test_no_imported_network_permission(tmp_path,url):
    with session(tmp_path) as (c,m):
        for route in ("preview","drafts","apps"):
            assert c.post("/api/"+route,json=registration(url=url)).status_code==422
        assert not m.snapshot()["drafts"]


def test_explicit_conflicts_and_draft_discard(tmp_path):
    data = registration(service="orders",release="v4")
    data["documents"]["guide.md"] = encoded("Service orders v3\nRequest timeout: 500 ms")
    with session(tmp_path) as (c,m):
        assert c.post("/api/apps",json=data).status_code==422
        saved = c.post("/api/drafts",json=registration()).json()
        assert c.delete("/api/drafts/store",params={"revision":saved["revision"]}).status_code==200
        assert not m.snapshot()["drafts"]
