from copy import deepcopy
import json
from time import time_ns
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from lab87.demo import example, workspace
from lab87.study import DOC, NAMESPACE
from ops86 import investigate
from ops86.server import create_app
from ops87.onboard import compile_documents
from ops87.otel import normalize
from ops88.reasoning import packet

URL = "http://127.0.0.1:8791"
HEADERS = {"X-AiOps":"live"}


def trigger(tmp_path, variant):
    app = create_app(tmp_path,8791,collect=False)
    monitor = app.state.monitor
    monitor.register("catalog","Catalogue",None,compile_documents([DOC],NAMESPACE))
    item = monitor.apps["catalog"]
    now = time_ns()
    for end in (now-1_000_000_000,now):
        body = example(end)
        parent, child, _ = [r["scopeSpans"][0]["spans"][0] for r in body["resourceSpans"]]
        if variant=="other_trace":
            child["traceId"] = "a"*32
        elif variant=="other_parent":
            child["parentSpanId"] = "b"*16
        elif variant=="overlap":
            child["startTimeUnixNano"] = str(end-700_000_000)
        elif variant=="missing":
            child["attributes"].pop()
        elif variant=="slow":
            child["attributes"][-1]["value"]["doubleValue"] = 0.
        elif variant=="conflict":
            second = deepcopy(child)
            second["spanId"] = "c"*16
            second["attributes"][-1]["value"]["doubleValue"] = 0.
            body["resourceSpans"][1]["scopeSpans"][0]["spans"].append(second)
        for event,span,wait in normalize(item.policy,"traces",body,monitor.clock()):
            monitor.ingest(item,event,span=span,lock_wait=wait)
    return monitor.active["catalog","storefront"]


@pytest.mark.parametrize("variant,verdict,lock",[
    ("nested","supported","supported"),("other_trace","symptom",None),("other_parent","symptom",None),
    ("overlap","symptom",None),("missing","symptom","incomplete"),("slow","symptom","opposed"),
    ("conflict","ambiguous","supported"),
])
def test_only_nested_measured_lock_supports_downstream_diagnosis(tmp_path,variant,verdict,lock):
    case = trigger(tmp_path,variant)
    inquiry = case["inquiry"]
    assert inquiry["verdict"]==verdict and not inquiry["authority"]
    locks = [h for h in inquiry["candidates"] if h["cause"]=="relation_lock"]
    assert (locks[0]["state"] if locks else None)==lock
    if variant=="nested":
        assert case["investigation"]["ranking"][0] == {"service":"catalog","cause":"relation_lock"}
        assert locks[0]["path"] and "245 ms" in investigate.answer(case,"Quelle attente SQL ?")["text"]
    if variant=="conflict":
        assert not case.get("proposal")
    if variant=="other_parent":
        assert not inquiry["agents"]["dependencies"]
        assert all(h["state"]=="unlinked" for h in inquiry["candidates"] if h["service"]=="catalog")
    if variant=="slow":
        assert "Contre-indice" in investigate.answer(case,"Qu’est-ce qui contredit cette piste ?")["text"]
    for h in inquiry["candidates"]:
        for ref in h["support"]+h["against"]+h["path"]:
            assert ref in inquiry["entries"]
    for entry in inquiry["entries"].values():
        assert set(entry["documents"]) <= case["evidence"]["citations"].keys()


@pytest.mark.parametrize("cpu,verdict",[(.98,"ambiguous"),(.25,"supported")])
def test_independent_cpu_pool_and_masked_log_evidence(tmp_path,cpu,verdict):
    monitor = create_app(tmp_path,8791,collect=False).state.monitor
    policy = compile_documents([DOC.parents[1]/"cold-start/dispatch.md"],NAMESPACE)
    monitor.register("private","private-account",None,policy)
    for i in range(2):
        monitor.ingest(monitor.apps["private"],dict(namespace=NAMESPACE,service="routing",version="v3",
            at=monitor.clock(),id=str(i),db_used=24,db_wait_ms=1567,cpu_ratio=cpu,
            message="ERROR DB_ACQUIRE_TIMEOUT private-user@example.test"))
    case = monitor.active["private","routing"]
    inquiry = case["inquiry"]
    assert inquiry["verdict"]==verdict
    assert all(inquiry["agents"][agent] for agent in ("logs","infrastructure","documents","measurements"))
    assert "private-user" not in json.dumps(inquiry)
    if cpu>.9:
        assert not case.get("proposal")
        assert "Comparer le début" in case["investigation"]["first"]
    else:
        assert "CPU" in investigate.answer(case,"Contre-indices ?")["text"]
        assert "1567 ms" in case["proposal"]["basis"] and "Pression CPU" in case["proposal"]["basis"]
    wire = json.dumps(packet(case))
    assert "pool_pressure" in wire and "cpu_pressure" in wire
    for private in ("1567","routing","DB_ACQUIRE_TIMEOUT","dispatch.md","private",NAMESPACE,case["id"]):
        assert private not in wire


def test_conversation_is_case_bound_versioned_and_erasable(tmp_path):
    app = workspace(tmp_path,8791,collect=False)
    monitor = app.state.monitor
    path = "/api/incidents/"+monitor.active["catalog","storefront"]["id"]
    other = "/api/incidents/"+monitor.active["catalog","catalog"]["id"]
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        result = client.post(path+"/ask",json={"question":"Pourquoi catalog ? texte-confidentiel"}).json()
        assert "245 ms" in result["text"] and result["subject"]=="catalog"
        assert not client.get(other).json().get("conversation")
        assert "conversation" not in client.get("/api/live").text
        assert "texte-confidentiel" not in client.get(path).text
    restored = create_app(tmp_path,8791,collect=False)
    with TestClient(restored,base_url=URL,headers=HEADERS) as client:
        assert client.post(path+"/ask",json={"question":"Et lui ?"}).json()["subject"]=="catalog"
        assert client.post(path+"/ask",json={"question":"Quelles sources ?"}).json()["sources"]
        for _ in range(8):
            client.post(path+"/ask",json={"question":"Pourquoi ?"}).raise_for_status()
        history = client.get(path).json()
        assert len(history["conversation"])==8
        assert client.delete(path+"/conversation").json()["cleared"]
        with pytest.raises(ValueError):
            restored.state.monitor.remember(history["id"],history["revision"],result)
        assert client.get(path).json()["conversation"]==[]
    assert create_app(tmp_path,8791,collect=False).state.monitor.incidents[history["id"]]["conversation"]==[]


def test_provider_never_receives_questions_or_untrusted_evidence(tmp_path,monkeypatch):
    item = trigger(tmp_path,"nested")
    model = Mock(return_value=("connected",'{"steps":["Consulter les verrous."],"ref":"E999"}'))
    monkeypatch.setattr(investigate.nvidia,"chat",model)
    res = investigate.answer(item,"comment resourdre ? entreprise-confidentielle","nvidia")
    assert res["status"]=="rejected" and not res["authority"]
    sent = str(model.call_args)
    assert "hypotheses" in sent and "relation_lock" in sent
    assert not any(x in sent for x in ("catalog","storefront","245","455","resourdre","confidentielle"))
    ref = item["inquiry"]["candidates"][0]["support"][0]
    model.return_value = "connected",json.dumps(dict(steps=["Consulter les verrous."],ref=ref))
    result = investigate.answer(item,"Comment résoudre ?","nvidia")
    assert result["anchor"]==ref and result["references"][0]==ref
    other = next(k for k,v in item["inquiry"]["entries"].items() if v["signal"]=="timeout")
    model.return_value = "connected",json.dumps(dict(steps=["Consulter les verrous."],ref=other))
    assert investigate.answer(item,"Comment résoudre ?","nvidia")["status"]=="rejected"


def test_demo_contrary_cpu_and_runbook_stay_with_their_service(tmp_path):
    from lab88.demo import workspace as processing
    monitor = processing(tmp_path,8791,collect=False).state.monitor
    invoice = monitor.active["processing","facturation"]
    result = investigate.answer(invoice,"Pourquoi pas le CPU ?")
    assert "Contre-indice" in result["text"] and "34 %" in result["text"]
    assert "[E3]" in result["steps"][0] and "facturation" in result["steps"][0]
    guidance = investigate.answer(invoice,"Comment résoudre ?")
    assert any("rétention" in doc["statement"] for doc in guidance["sources"])
    assert "livraison" not in json.dumps(guidance)
    competing = monitor.active["processing","livraison"]
    assert competing["inquiry"]["verdict"]=="ambiguous" and not competing.get("proposal")
