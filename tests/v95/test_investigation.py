from copy import deepcopy
from time import time

from fastapi.testclient import TestClient
import pytest

from lab95.study import DOC,EXPECTED,compile_documents,fixture,ingest,packet
from ops86.server import create_app
from ops95.investigation import check


@pytest.mark.parametrize("label",EXPECTED)
def test_exact_request_evidence(tmp_path,label):
    request,events = fixture(tmp_path,label,0)
    outcome = check(**request)
    assert (outcome["state"] if outcome else "abstain")==EXPECTED[label]
    if outcome:
        assert outcome["events"]==events and not outcome["authority"]
        request["policy"]["references"][outcome["documents"][0]]["statement"]="modified"
        assert check(**request) is None


def test_after_confirmation_history_and_reversible_review(tmp_path):
    clock = int(time())-15
    policy = compile_documents([DOC],"trial/lab/web/demo")
    app = create_app(tmp_path,collect=False)
    m = app.state.monitor
    m.register("demo","Demo",None,policy)
    source = m.apps["demo"]
    m.clock = source.learner.clock = source.learner.journal.clock = lambda:clock
    ingest(m,source,packet(policy,"storefront",clock,1,trace=9))
    clock += 1
    end = clock
    ingest(m,source,packet(policy,"storefront",end,2))
    case, = m.active.values()
    original = deepcopy(case)
    clock += 1
    ingest(m,source,packet(policy,"catalog",end,3,parent=2,duration=450,wait=230))
    assert case["followup"]["state"]=="supported"
    assert {k:case[k] for k in original}==original
    assert "followup" not in m.history("demo",end)["cases"][0]
    path = "/api/incidents/"+case["id"]+"/verification"
    review = dict(revision=0,cause="relation_lock",action="configuration",outcome="improved")
    with TestClient(app,base_url="http://127.0.0.1:8790",headers={"X-AiOps":"live"}) as c:
        assert c.post(path,json=review).status_code==409
        for i in range(3):
            clock += 1
            ingest(m,source,packet(policy,"storefront",clock,10+i,trace=30+i,duration=5))
        assert case["resolved"]
        assert c.post(path,json=review).status_code==200
        assert c.post(path,json=review).status_code==409
    restored = create_app(tmp_path,collect=False)
    m = restored.state.monitor
    source = m.apps["demo"]
    now = int(time())-1
    for i in range(2):
        ingest(m,source,packet(policy,"storefront",now+i,20+i,trace=12))
    current, = m.active.values()
    assert m.memories(current)[0]["cause"]=="relation_lock"
    assert not m.memories(dict(current,operation_id="other"))
    assert not m.memories(dict(current,app="other"))
    with TestClient(restored,base_url="http://127.0.0.1:8790",headers={"X-AiOps":"live"}) as c:
        assert c.post(path,json=dict(revision=1,cause="withdraw")).status_code==200
        assert not m.memories(current)
        assert not m.history("demo",uid=case["id"])["cases"][0].get("verification")
