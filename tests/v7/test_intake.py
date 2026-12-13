from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from ops7.api import create_app
from ops7.profile import Profile, digest
from ops7 import store

HEADERS = {"Authorization":"Bearer source"}
BASE = "http://127.0.0.1:8770"


def event():
    return dict(id=str(uuid4()), service="orders", instance="orders-a", kind="log", operation="submit",
                at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
                data=dict(level="info", code="started"))


@pytest.fixture
def profile(tmp_path):
    registry = {"credentials":{"source-orders":digest("source"),"viewer":digest("viewer")}}
    (tmp_path/"registry.json").write_text(json.dumps(registry))
    return Profile(tmp_path,tmp_path,"unused","observe")


def test_atomic_acceptance_restart_and_capacity(profile):
    first = event()
    for duplicate in (0,1):
        with TestClient(create_app(profile=profile, capacity=2), base_url=BASE, headers=HEADERS) as client:
            def send(*items):
                return client.post("/v1/telemetry", json=dict(schema=1, events=items))
            result = send(first)
            assert result.status_code == 202 and result.json()["duplicate"] == duplicate
            assert send(event(), dict(first, data=dict(level="warning",code="retry"))).status_code == 409
            assert send(event(), event()).status_code == 503
            foreign = dict(first, service="reports", operation="render", instance="renderer-a")
            assert send(event(), foreign).status_code == 403
            assert send(event(), dict(first, secret="private-canary")).status_code == 422
            assert client.get("/health/ready").status_code == 403
            status = client.get("/health/ready", headers={"Authorization":"Bearer viewer"}).json()
            assert status["pending"] == 1 and status["degraded"]
    assert b"private-canary" not in (profile.home/"platform.sqlite").read_bytes()


def test_untrusted_origin_limits_and_unavailable_disk(profile, monkeypatch):
    with TestClient(create_app(profile=profile), base_url=BASE) as client:
        url = "/v1/telemetry"
        assert client.post(url,json={}).status_code == 401
        assert client.post(url, headers=HEADERS|{"origin":"https://bad.invalid"}, json={}).status_code == 403
        assert client.post(url,headers=HEADERS,json={"events":["x"*262144]}).status_code == 413
        body = dict(schema=1,events=[event()])
        monkeypatch.setattr("ops7.api.time", type("Clock", (), {"time":staticmethod(lambda: 2e9)}))
        for _ in range(50):
            assert client.post(url, headers=HEADERS,json=body).status_code == 202
        assert client.post(url, headers=HEADERS,json=body).status_code == 429
        def fail(*_):
            raise sqlite3.OperationalError("unavailable")
        monkeypatch.setattr(store, "accept_batch", fail)
        assert client.post(url, headers=HEADERS,json=body).status_code == 503
