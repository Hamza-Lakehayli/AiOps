from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from lab88.demo import workspace
from ops86 import investigate
from ops86.guidance import criteria, procedures, provenance
from ops86.operations import prioritize
from ops86.server import create_app
from ops87.onboard import compile_documents

HEADERS = {"X-AiOps":"live"}
URL = "http://127.0.0.1:8791"


@pytest.fixture
def demo(tmp_path):
    return workspace(tmp_path,8791,collect=False)


@pytest.mark.parametrize("limit,phrase",[
    (375,"Check: Compare the last request with the upstream service."),
    (815,"Vérifier: comparer les derniers appels avec le service amont."),
])
def test_original_procedure_and_threshold_follow_registered_document(tmp_path,limit,phrase):
    app = create_app(tmp_path,8791,collect=False)
    monitor = app.state.monitor
    scope = "example/lab/upload/docs"
    with TemporaryDirectory() as docs:
        doc = Path(docs)/"guide.md"
        doc.write_text(f"Service api v2\nRequest timeout: {limit} ms\n{phrase}\n"
                       "Service unrelated v1\nCheck: Do not use this passage.",encoding="utf8")
        contract = compile_documents([doc],scope)
    monitor.register("demo","Demo",None,contract)
    for index in range(2):
        monitor.ingest(monitor.apps["demo"],dict(service="api",version="v2",id=str(index),
                       at=monitor.clock(),namespace=scope,duration_ms=900))
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        body = client.get("/api/live").json()
        case, = body["incidents"]
        assert case["provenance"]["criteria"]==[f"Durée < {limit} ms"]
        assert case["proposal"]["origin"]=="catalogue"
        assert f"< {limit} ms" in case["proposal"]["verification"]
        assert phrase not in str(body)
        route = "/api/incidents/"+case["id"]
        result = client.post(route+"/ask",json={"question":"Comment résoudre ?"}).json()
        assert result["origins"]["procedures"]=="document"
        doc, = result["procedures"]
        assert doc["service"]=="api" and doc["locator"]=="line 3"
        assert next(s for s in result["sources"] if s["ref"]==doc["key"])["statement"]==phrase
        assert "unrelated" not in str(result)
        assert client.get(route).json()["conversation"][-1]["origins"]==result["origins"]


def test_unlinked_or_edited_document_cannot_supply_a_procedure(demo):
    case = deepcopy(demo.state.monitor.active["catalog","storefront"])
    doc, = procedures(case)
    assert doc["service"]=="catalog"
    for h in case["inquiry"]["candidates"]:
        if h["service"]=="catalog":
            h["path"]=[doc["ref"]]
    assert not procedures(case)
    real = demo.state.monitor.active["catalog","storefront"]
    real["evidence"]["citations"][doc["key"]]["statement"]="Altered text"
    with TestClient(demo,base_url=URL,headers=HEADERS) as client:
        route = "/api/incidents/"+real["id"]
        item = client.get(route).json()
        assert not item["provenance"]["procedures"] and doc["key"] not in item["evidence"]["citations"]
        assert "Altered text" not in client.post(route+"/ask",json={"question":"Quelles sources ?"}).text


def test_model_history_keeps_facts_and_recovery_separate_from_generated_check(demo,monkeypatch):
    case = demo.state.monitor.active["catalog","catalog"]
    route = "/api/incidents/"+case["id"]
    check = "Examiner les transactions bloquantes."
    monkeypatch.setattr(investigate.advisor,"local",Mock(return_value='{"steps":["'+check+'"]}'))
    with TestClient(demo,base_url=URL,headers=HEADERS) as client:
        answer = client.post(route+"/ask",json={"question":"Comment résoudre ?", "provider":"local"}).json()
        turn, = client.get(route).json()["conversation"]
        assert turn["text"]==answer["facts"] and "245 ms" in turn["text"] and check not in turn["text"]
        assert turn["steps"]==[check] and turn["origins"]["steps"]=="model"
        assert "300 ms" in turn["recovery"] and turn["origins"]["recovery"]=="rules"
        assert turn["origins"]["procedures"]=="document"


def test_old_closure_does_not_invent_recovery_samples(demo):
    monitor = demo.state.monitor
    case = deepcopy(monitor.active["catalog","catalog"])
    case.pop("onset")
    case["resolved"] = case["opened"]+60
    assert monitor.present(case,case["resolved"])["healthy_streak"] is None
    result = investigate.answer(case,"Comment résoudre ?")
    assert "clôturée après 60 s" in result["text"] and "trois observations" not in result["text"]


def test_mixed_advice_separates_generated_content_from_fixed_templates(demo):
    case = deepcopy(demo.state.monitor.active["processing","livraison"])
    case["investigation"].update(provider="nvidia",status="validated",model_selected=True)
    case["investigation"]["advice"].append(dict(origin="model",provider="nvidia",text="Comparer les attentes du pool."))
    guide=provenance(case)
    assert [a["origin"] for a in guide["advice"]]==["rules","model"]
    assert "Comparer le début" in guide["advice"][0]["text"]
    assert guide["advice"][1]["text"]=="Comparer les attentes du pool."
    assert not guide["plan"] and "CPU ≤ 90 %" in guide["criteria"]


@pytest.mark.parametrize("choice,status",[("pool","validated"),("restart","rejected")])
def test_nemotron_only_selects_admissible_checks(demo,monkeypatch,choice,status):
    case = deepcopy(demo.state.monitor.active["processing","livraison"])
    case["investigation"].update(provider="nvidia",status="pending")
    model = Mock(return_value=("connected",'{"check":"'+choice+'"}'))
    monkeypatch.setattr(investigate.nvidia,"chat",model)
    result = prioritize(case)
    model.assert_called_once()
    assert result["ranking_status"]==result["status"]==status
    assert result["model_selected"]==(status=="validated") and result["elapsed_ms"]>=0
    assert result["wording_status"]=="local" and result["advice"][0]["origin"]=="rules"
    case["investigation"]["checks"]=["pool"]
    assert prioritize(case)["ranking_status"]=="skipped" and model.call_count==1
    assert "livraison" not in str(model.call_args_list)
    assert "processing.md" not in str(model.call_args_list)
    assert "1540" not in str(model.call_args_list)


def test_rejection_and_legacy_attribution_cannot_claim_model_authorship(demo):
    case = deepcopy(demo.state.monitor.active["catalog","catalog"])
    case["investigation"].update(provider="nvidia",model_selected=True,status="rejected")
    assert case["investigation"]["model_selected"] and case["investigation"]["status"]=="rejected"
    assert provenance(case)["advice"][0]["origin"]=="rules"
    case["investigation"].pop("advice")
    case["investigation"]["status"]="validated"
    assert provenance(case)["advice"][0]["origin"]=="legacy"
    for rule in case["evidence"]["evidence"].values():
        rule.pop("comparator")
    assert criteria(case)==[]


def test_probe_failure_is_not_a_server_response_and_generated_doc_is_not_uploaded(tmp_path):
    app = create_app(tmp_path,8791,collect=False)
    m = app.state.monitor
    probe = m.apps["aiops"]
    for i in range(2):
        m.ingest(probe,dict(namespace=probe.policy["namespace"],service="http",version="v1",
                            id=str(i),at=m.clock(),duration_ms=1750,status=504),
                 probe_error="Délai de connexion dépassé")
    entry, = m.snapshot()["incidents"]
    assert entry["detection"]["probe_error"]=="Délai de connexion dépassé"
    assert entry["provenance"]["measurement"]=="probe"
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        result=client.post("/api/incidents/"+entry["id"]+"/ask",json={"question":"Quelles sources ?"}).json()
        assert result["origins"]["sources"]=="probe"
        assert result["origins"]["procedures"]=="probe"
