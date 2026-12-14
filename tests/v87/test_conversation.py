import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from lab87.demo import workspace
from ops86 import investigate


@pytest.fixture
def conversation(tmp_path):
    app = workspace(tmp_path,8791,collect=False)
    with TestClient(app,base_url="http://127.0.0.1:8791",headers={"X-AiOps":"live"}) as client:
        case, = [c for c in client.get("/api/live").json()["incidents"] if c["service"] == "catalog"]
        path = "/api/incidents/"+case["id"]
        yield client,path,client.get(path).json()


def test_typo_uses_selected_advisor_and_keeps_all_private_evidence_local(conversation,monkeypatch):
    client,path,case = conversation
    steps = ["Identifier les transactions bloquantes.", "Comparer la durée des attentes de verrou."]
    ref = next(k for k,e in case["inquiry"]["entries"].items() if e["signal"]=="relation_lock")
    model = Mock(return_value=("connected",json.dumps({"steps":steps,"ref":ref})))
    monkeypatch.setattr(investigate.nvidia,"chat",model)
    question = "comment resourdre ?"
    result = client.post(path+"/ask",json=dict(question=question,provider="nvidia",previous="private-note")).json()
    assert result["topic"] == "resolve" and result["status"] == "validated"
    assert result["steps"] == steps and not result["authority"]
    assert all(word in result["text"] for word in ("245 ms","150 ms","trois requêtes",*steps))
    assert {s["ref"] for s in result["sources"]} <= case["evidence"]["citations"].keys()
    assert case["evidence"]["database"]["document"] in {s["ref"] for s in result["sources"]}
    sent = str(model.call_args)
    assert all(value not in sent for value in (question,"resourdre","private-note",case["id"],case["trace"],
                                             case["name"],"catalog","245","150","455","Database lock wait"))
    next_step = client.post(path+"/ask",json=dict(question="Et après ?",previous=result["check"])).json()
    assert next_step["check"] == "latency" and next_step["status"] == "local"
    model.assert_called_once()


@pytest.mark.parametrize("reply",[
    ("timeout",None), ("connected","not JSON"), ("connected",'{"steps":["Redémarrer le serveur."]}'),
    ("connected",'{"steps":["Identifier les transactions bloquantes.","Supprimer le verrou."]}'),
    ("connected",'{"steps":["Vérifier le CPU."]}'), ("connected",'{"steps":["Vérifier les 45 verrous."]}'),
    ("connected",'{"steps":["Vérifier le verrou."],"command":"run"}'),
])
def test_unavailable_or_invalid_advice_returns_local_evidence(conversation,monkeypatch,reply):
    client,path,_ = conversation
    monkeypatch.setattr(investigate.nvidia,"chat",Mock(return_value=reply))
    data = client.post(path+"/ask",json=dict(question="Comment résoudre ce problème ?",provider="nvidia")).json()
    assert data["status"] in ("timeout","rejected") and not data["authority"]
    assert data["steps"] == [investigate.CHECKS["lock"]] and "245 ms" in data["text"]


def test_local_host_and_http_recovery_are_distinct(monkeypatch):
    model = Mock(return_value='{"steps":["Comparer la consommation CPU avant et après le pic."]}')
    monkeypatch.setattr(investigate.advisor,"local",model)
    case = dict(app="host",service="cpu",reason="CPU ≥ 90 %",opened=1000,resolved=1042,
                evidence=dict(observed=99.9,threshold=90))
    host = investigate.answer(case,"comment resourdre ?","local")
    assert host["status"] == "validated" and "99.9 %" in host["text"] and "42 s" in host["text"]
    assert "récidive" in host["text"] and not host["authority"]
    item = dict(app="example",service="http",reason="Connexion impossible",evidence={})
    http = investigate.answer(item,"comment resourdre ?")
    assert "port" in http["text"] and "trois observations" in http["text"]
    model.assert_called_once()


def test_action_unknown_and_document_lookup_do_not_invoke_inference(conversation,monkeypatch):
    client,path,_ = conversation
    model = Mock(side_effect=AssertionError("No provider needed"))
    monkeypatch.setattr(investigate.nvidia,"chat",model)
    for question,topic in (("Redémarre le service", "action"),("Quel jour férié ?", "unknown"),
                           ("Quelles sources ?", "docs"),("Depuis quand ?", "timeline")):
        result = client.post(path+"/ask",json=dict(question=question,provider="nvidia")).json()
        assert result["topic"] == topic and result["status"] == "local" and not result["authority"]
        if topic == "docs":
            assert result["sources"]
    model.assert_not_called()
