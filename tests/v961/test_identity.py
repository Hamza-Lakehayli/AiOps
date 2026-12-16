from urllib.parse import parse_qs,urlsplit
from time import time

from fastapi.testclient import TestClient
import httpx
import pytest

from ops86.server import create_app
from ops961.auth import CLIENT,Keycloak


@pytest.fixture
def console(tmp_path):
    app = create_app(tmp_path,18960,keycloak=True,collect=False)
    with TestClient(app,base_url="http://127.0.0.1:18960",headers={"X-AiOps":"live"},
                    follow_redirects=False) as client:
        yield client


def begin(client):
    redirect = client.get("/")
    assert redirect.status_code==303
    parts = urlsplit(redirect.headers["location"])
    assert parts.hostname=="localhost" and parts.port==18080
    query = parse_qs(parts.query)
    assert query["code_challenge_method"]==["S256"] and "code_verifier" not in query
    return {k:v[0] for k,v in query.items()}


def test_default_denial_and_browser_binding(console):
    assert console.get("/health/live").status_code==200
    for path in ("/api/live","/metrics","/api/apps/aiops","/api/incidents/missing"):
        assert console.get(path).status_code==401
    query = begin(console)
    console.cookies.clear()
    assert console.get("/auth/callback",params=dict(state=query["state"],code="test")).status_code==401
    assert console.post("/api/apps/aiops/events",json={},headers={"Authorization":"Bearer invalid"}).status_code==401


@pytest.mark.parametrize("role",["viewer","operator","none","wrong_nonce","expired"])
def test_session_roles_logout_and_single_use(console,role,monkeypatch):
    query = begin(console)
    async def exchange(self,*args,**kwargs):
        assert kwargs["data"]["code_verifier"]
        return httpx.Response(200,json=dict(id_token="test-id-token"),request=httpx.Request("POST","http://localhost"))
    async def decode(self,token):
        return dict(azp=CLIENT,nonce=query["nonce"] if role!="wrong_nonce" else "other",
                    exp=int(time()+300),aiops_roles=["aiops-"+("viewer" if role=="expired" else role)])
    monkeypatch.setattr(httpx.AsyncClient,"post",exchange)
    monkeypatch.setattr(Keycloak,"decode",decode)
    params=dict(state=query["state"],code="fixture")
    result = console.get("/auth/callback",params=params)
    assert console.get("/auth/callback",params=params).status_code==401
    if role in ("none","wrong_nonce"):
        assert result.status_code==(401 if role=="wrong_nonce" else 403)
        assert console.get("/api/live").status_code==401
        return
    assert result.status_code==303 and "HttpOnly" in result.headers["set-cookie"]
    assert "test-id-token" not in result.headers["set-cookie"]
    if role=="expired":
        monkeypatch.setattr("ops961.auth.time",lambda:time()+301)
        assert console.get("/api/live").status_code==401
        return
    assert console.get("/api/live").json()["account"]["role"]==role
    assert console.post("/api/apps",json={}).status_code==(403 if role=="viewer" else 422)
    assert console.delete("/api/apps/aiops").status_code==(403 if role=="viewer" else 409)
    assert console.post("/api/logout",json={},headers={"Origin":"https://other.invalid"}).status_code==403
    cookie = console.cookies.get("aiops_18960")
    assert console.post("/api/logout",json={}).status_code==200
    assert console.get("/api/live",headers={"Cookie":"aiops_18960="+cookie}).status_code==401


def test_expired_state_is_rejected(console,monkeypatch):
    query = begin(console)
    monkeypatch.setattr("ops961.auth.time",lambda:time()+200)
    assert console.get("/auth/callback",params=dict(state=query["state"],code="test")).status_code==401


def test_protected_workspace_rejects_accidental_downgrade(tmp_path):
    create_app(tmp_path,18960,keycloak=True,collect=False)
    with pytest.raises(ValueError,match="Keycloak"):
        create_app(tmp_path,18960,collect=False)
