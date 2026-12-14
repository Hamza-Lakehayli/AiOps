import json
import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from ops7.profile import Profile, digest
from ops8 import nvidia
from ops83 import server

BASE = "http://127.0.0.1:8785"


@pytest.fixture
def client(tmp_path):
    with TestClient(server.create_app(demo_home=tmp_path), base_url=BASE) as session:
        yield session


def test_all_cases_render_and_questions_resolve_to_their_own_evidence(client, monkeypatch):
    cloud = Mock(side_effect=AssertionError("Unexpected cloud request"))
    monkeypatch.setattr(nvidia, "chat", cloud)
    cases = client.get("/api/cases").json()["cases"]
    assert len(cases) == 12
    for case in cases:
        data = client.post("/api/report", json={"uid":case["uid"]}).json()
        r = data["report"]
        assert not r["authority"] and r["source"] == "synthetic_demo"
        ids = {f["id"] for f in r["observations"]} | {h["citation"] for h in r["documentation"]["hits"]}
        for text in ("Pourquoi ce diagnostic ?", "Quel impact client ?", "Que manque-t-il ?", "Voir les sources",
                     "Quelle autre hypothèse ?", "Quand ?", "CPU ?", "Show the trace", "Prochaine vérification ?"):
            out = client.post("/api/question", json={"ref":data["ref"], "text":text}).json()
            assert out["topic"] and not out["authority"] and set(out["references"]) <= ids
    cloud.assert_not_called()


def test_timeout_fallback_follow_up_and_refusal(client, monkeypatch):
    cloud = Mock(return_value=("timeout", None))
    monkeypatch.setattr(nvidia, "chat", cloud)
    data = client.post("/api/report", json={"uid":"pool","provider":"nvidia"}).json()
    assert data["report"]["advisor"]["status"] == "timeout"
    assert data["report"]["immediate"] == "payment_pool"
    question = dict(ref=data["ref"], text="Le CPU ?")
    result = client.post("/api/question", json=question).json()
    assert result["topic"] == "cpu" and result["references"]
    follow = client.post("/api/question", json=dict(question, text="Pourquoi ?", previous="cpu")).json()
    assert "CPU" in follow["text"] and "Non confirmé" in follow["text"]
    refused = client.post("/api/question", json=dict(question, text="Redémarre le service")).json()
    assert not refused["topic"] and not refused["authority"]
    assert cloud.call_count == 1


def test_revision_conflict_and_original_diagnosis_are_preserved(client):
    data = client.post("/api/report", json={"uid":"pool"}).json()
    review = dict(ref=data["ref"], revision=0, conclusion="unknown", note="Vérifier les mesures SQL.")
    assert client.post("/api/review", json=dict(review, conclusion="other")).status_code == 422
    assert client.post("/api/review", json=review).status_code == 200
    assert client.post("/api/review", json=review).status_code == 409
    assert client.post("/api/review", json=dict(review, revision=1, conclusion="payment_cpu")).status_code == 200
    refreshed = client.post("/api/report", json={"uid":"pool"}).json()
    assert refreshed["report"]["immediate"] == "payment_pool"
    assert [v["revision"] for v in refreshed["reviews"]] == [2,1]
    assert not client.post("/api/report", json={"uid":"cpu"}).json()["reviews"]
    assert client.post("/api/question", json=dict(ref="a"*64, text="impact")).status_code == 409


def test_access_boundaries(client):
    assert client.post("/api/report", json={"uid":"pool"}, headers={"Origin":"https://example.org"}).status_code == 403
    assert client.get("/api/cases", headers={"host":"invalid.local"}).status_code == 403
    assert client.post("/api/report", json={"uid":"fake"}).status_code == 404
    assert client.post("/api/report", json={"uid":"pool","path":"wrong"}).status_code == 422
    assert client.get("/static/other.js").status_code == 404


def test_viewer_cannot_write_and_reference_is_actor_bound(tmp_path, monkeypatch):
    profile = Profile(tmp_path, tmp_path, "unused", "observe")
    (tmp_path/"registry.json").write_text(json.dumps({"credentials":{k:digest(k) for k in ("viewer","operator")}}))
    with closing(sqlite3.connect(tmp_path/"platform.sqlite")) as db, db:
        db.execute("CREATE TABLE incidents(id,service,family,opened,state,scope,journey)")
        db.execute("INSERT INTO incidents VALUES('abc','gateway','checkout_latency',1,'open','pilot/lab','checkout')")
        db.execute("INSERT INTO incidents VALUES('xyz','gateway','checkout_latency',2,'open','other/lab','checkout')")
    monkeypatch.setattr(server, "run", lambda *_:server.demo("pool","off"))
    with TestClient(server.create_app(profile=profile), base_url=BASE) as session:
        assert session.get("/api/cases").status_code == 401
        session.headers["Authorization"] = "Bearer viewer"
        inbox = session.get("/api/cases").json()
        assert not inbox["writable"] and [c["uid"] for c in inbox["cases"]] == ["abc"]
        assert session.post("/api/report", json={"uid":"xyz"}).status_code == 404
        data = session.post("/api/report", json={"uid":"abc"}).json()
        review = dict(ref=data["ref"], revision=0, conclusion="unknown", note="Autre cause")
        assert session.post("/api/review", json=review).status_code == 403
        session.headers["Authorization"] = "Bearer operator"
        assert session.post("/api/review", json=review).status_code == 409
        review["ref"] = session.post("/api/report", json={"uid":"abc"}).json()["ref"]
        assert session.post("/api/review", json=review).json()["reviews"][0]["actor"] == "operator"
