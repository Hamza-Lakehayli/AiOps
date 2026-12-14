import json
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from ops86 import impact, investigate
from ops86.server import create_app


def incident():
    measure = dict(service="http",metric="error_rate",observed=14/21,threshold=.02,
                   count=21,first=40.5,last=79.94,breach=True,documents=["doc"])
    return dict(app="business",name="application-privee",service="http",reason="error_rate",
                id="confidential-id",opened=80,resolved=132,probe=True,
                evidence=dict(evidence={"rate":measure},latest_fields={"status":200},
                              citations={"doc":dict(statement="private-document")}),
                inquiry=dict(entries={"E2":dict(signal="error_rate",source="rate")},verdict="symptom",
                             candidates=[dict(cause="error_rate",state="symptom",service="http",
                                              path=[],support=["E2"],against=[],missing=[])]))


REPLY = dict(impact="Si les clients suivent la route de la sonde, ils pourraient rencontrer des erreurs.",
             verification="Les journaux des requêtes clients montrent-ils des erreurs pendant cet intervalle ?")


def test_impact_numerator_and_recovery_are_not_customer_counts_or_downtime():
    data = investigate.answer(incident(),"Quel impact ?")
    assert data["references"]==["E2"] and data["sources"][0]["ref"]=="doc"
    assert all(s in data["text"] for s in ("21 contrôles","14 échecs","66,67 %","2 %","39,44 s","HTTP 200",
                                         "52 s","ne mesure pas la part des clients","ne mesure pas la durée"))
    assert not data["steps"] and data["status"]=="local"
    case = incident()
    case.update(probe=False,resolved=None)
    result = investigate.answer(case,"Quel impact sur les clients du serveur ?")
    assert "réponses HTTP observées" in result["text"] and "sonde" not in result["text"]
    assert "52 s" not in result["text"]


def test_model_interprets_impact_without_receiving_numbers_names_or_question(monkeypatch):
    chat = Mock(return_value=("connected",json.dumps(REPLY)))
    monkeypatch.setattr(investigate.nvidia,"chat",chat)
    result = investigate.answer(incident(),"Quel impact sur mon compte confidentiel ?","nvidia")
    assert result["status"]=="validated" and result["interpretation"]==REPLY["impact"]
    assert REPLY["verification"] in result["text"] and result["elapsed_ms"]>=0
    messages = chat.call_args.args[0]
    categorical = json.loads(messages[1]["content"])
    assert categorical["scope"]=="probe" and categorical["last_probe"]=="responding"
    for private in ("confidentiel","private-document","application-privee","confidential-id","66.66","52","200","39.44","21"):
        assert private not in str(messages)


@pytest.mark.parametrize("bad",[dict(REPLY,impact="Tous les clients sont touchés."),
    dict(REPLY,impact="Si la sonde teste la route, 14 clients pourraient avoir échoué."),
    dict(REPLY,verification="Redémarrer le serveur pour les utilisateurs ?"),dict(REPLY,command="restart")])
def test_invalid_impact_preserves_facts_and_labels_fallback(monkeypatch,bad):
    monkeypatch.setattr(impact,"local_impact",Mock(return_value=json.dumps(bad)))
    result = investigate.answer(incident(),"Quel impact ?","local")
    assert result["status"]=="rejected" and "interpretation" not in result
    assert "14 échecs" in result["text"] and not result["authority"]


def test_local_default_without_key_and_explicit_rules_dont_call_nvidia(tmp_path,monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY",raising=False)
    monkeypatch.setattr(investigate.nvidia,"ENV_FILE",tmp_path/".env")
    monkeypatch.setattr(investigate.nvidia,"chat",Mock(side_effect=AssertionError("No hosted inference")))
    local = Mock(return_value=json.dumps(REPLY))
    monkeypatch.setattr(impact,"local_impact",local)
    app = create_app(tmp_path,collect=False)
    monitor = app.state.monitor
    item = incident()
    item["app"]="aiops"
    item.pop("probe")
    monitor.incidents[item["id"]] = item
    path = "/api/incidents/"+item["id"]
    with TestClient(app,base_url="http://127.0.0.1:8790",headers={"X-AiOps":"live"}) as client:
        detail = client.get(path).json()
        assert detail["chat_provider"]=="local" and not detail["nvidia_configured"]
        for provider,expected in (("off","local"),("local","validated")):
            result = client.post(path+"/ask",json=dict(question="Quel impact ?",provider=provider)).json()
            assert result["status"]==expected and "21 contrôles" in result["facts"]
        assert client.get(path).json()["conversation"][-1]["elapsed_ms"]>=0
        local.assert_called_once()
        (tmp_path/".env").write_text("NVIDIA_API_KEY=project-test",encoding="utf8")
        detail = client.get(path).json()
        assert detail["chat_provider"]=="nvidia" and detail["nvidia_configured"]
        assert "project-test" not in str(detail)
