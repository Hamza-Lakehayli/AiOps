from copy import deepcopy
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from lab88.demo import workspace
from ops86.compare import compare
from ops86 import investigate


@pytest.fixture
def demo(tmp_path):
    return workspace(tmp_path,18791,collect=False)


def selected(demo):
    active = demo.state.monitor.active
    return [active["catalog","storefront"],active["catalog","catalog"],
            active["processing","facturation"],active["processing","livraison"]]


def test_verified_link_and_independent_objections(demo):
    cases = selected(demo)
    cases[0]["conversation"] = [dict(topic="next",subject="private",check="lock")]
    before = deepcopy(cases)
    r = compare(cases,"Ces incidents sont-ils liés ?")
    edge, = r["links"]
    assert (edge["parent"],edge["child"])==("A","B")
    assert "455 ms sur 520 ms" in r["synthesis"] and "245 ms" in r["cases"][1]["facts"]
    assert "transaction bloquante" in str(r["unknowns"]) and len(r["differences"])==2
    assert r["cases"][3]["verdict"]=="ambiguous" and not r["authority"]
    assert "private" not in str(r) and cases==before
    cases[0]["inquiry"]["entries"][edge["ref"]]["source"][0]="different"
    assert not compare(cases,"En commun ?")["links"]


def test_scoped_aliases_and_priority(demo):
    cases = selected(demo)[:2]
    r = compare(cases,"A:E1 B:E1")
    assert [c["references"][0]["id"] for c in r["cases"]]==[c["id"] for c in cases]
    assert compare(cases,"E1 ?")["topic"]=="alias"
    assert compare(cases,"Redémarre tout")["topic"]=="action"
    cases[0]["resolved"]=cases[0]["opened"]+1
    assert compare(cases,"Lequel en premier ?")["priority"]=="B"
    cases[1]["app"]="different"
    assert not compare(cases,"Sont-ils liés ?")["links"]


@pytest.fixture
def client(demo):
    with TestClient(demo,base_url="http://127.0.0.1:18791",headers={"X-AiOps":"live"}) as c:
        yield c


PATH = "/api/incidents/compare/ask"


def test_atomic_group_validation_and_isolation(client,demo,monkeypatch):
    items = selected(demo)[:2][::-1]
    ids = [c["id"] for c in items]
    body = dict(ids=ids,provider="nvidia",question="Ces incidents sont-ils liés ?")
    mock = Mock(return_value=("connected",'{"alias":"B"}'))
    monkeypatch.setattr(investigate.nvidia,"chat",mock)
    for changes in (dict(ids=ids[:1]),dict(ids=ids*2),dict(ids=["0"*32]*6),
                    dict(ids=["shop",ids[0]]),dict(question=" "),dict(question="x"*401),dict(extra=True)):
        assert client.post(PATH,json={**body,**changes}).status_code==422
    assert client.post(PATH,json=dict(body,ids=[ids[0],"0"*32])).status_code==404
    result = client.post(PATH,json=body).json()
    assert [c["id"] for c in result["cases"]]==ids
    assert result["links"][0]["parent"]=="B"
    mock.assert_not_called()
    answer = client.post(PATH,json=dict(body,question="Lequel en premier ? confidentiel")).json()
    assert answer["ranking_status"]=="validated" and answer["priority"]=="B"
    mock.assert_called_once()
    assert all(s not in str(mock.call_args) for s in [*ids,"catalog","455","confidentiel"])
    assert all(not i.get("conversation") for i in items)


@pytest.mark.parametrize("change",["delete","revision","resolved"])
def test_late_group_result_discarded(client,demo,monkeypatch,change):
    items = selected(demo)[:2]
    def chat(messages):
        if change=="delete":
            demo.state.monitor.incidents.pop(items[0]["id"])
        else:
            items[0][change]=1
        return "connected",'{"alias":"A"}'
    monkeypatch.setattr(investigate.nvidia,"chat",chat)
    response = client.post(PATH,json=dict(ids=[c["id"] for c in items],question="Qui en premier ?",provider="nvidia"))
    assert response.status_code==409
