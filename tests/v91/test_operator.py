from time import time

from fastapi.testclient import TestClient

from lab88.demo import workspace
from ops86.server import create_app


HEADERS = {"X-AiOps":"live"}
URL = "http://127.0.0.1:8791"


def test_approval_rechecked_at_submit_and_refusal_survives_refresh(tmp_path):
    app = workspace(tmp_path,8791,collect=False)
    monitor = app.state.monitor
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        cases = client.get("/api/live").json()["incidents"]
        case, = [i for i in cases if i["service"]=="catalog"]
        assert case["review"]["eligible"]
        assert case["investigation"]["specialists"]["dependencies"]>0
        uid = case["id"]
        monitor.clock = lambda:case["review"]["at"]+61
        detail = client.get("/api/incidents/"+uid).json()
        assert not detail["review"]["eligible"]
        assert client.post("/api/prevention/"+uid,json={"decision":"approved"}).status_code==409
        response = client.post("/api/prevention/"+uid,json={"decision":"declined"})
        assert response.json()["state"]=="declined" and not response.json()["authority"]
        assert monitor.active["catalog","catalog"]["id"]==uid
    restored = create_app(tmp_path,8791,collect=False).state.monitor
    assert restored.incidents[uid]["proposal"]["state"]=="declined"
    assert restored.incidents[uid]["evidence_at"]==case["evidence_at"]


def test_unrelated_observations_and_restart_cannot_renew_an_old_plan(tmp_path):
    app = workspace(tmp_path,8791,collect=False)
    monitor = app.state.monitor
    target = monitor.active["processing","facturation"]
    service = monitor.apps["processing"]
    assert monitor.review_state(target,time())["eligible"]
    # The same service starts returning normal data. Recovery is not yet confirmed.
    monitor.ingest(service,dict(namespace=service.policy["namespace"],service="facturation",
        version="v2",id="good",at=time(),cpu_ratio=.1,db_wait_ms=1,db_used=1))
    assert not target["resolved"] and not monitor.review_state(target,time())["eligible"]
    restored = create_app(tmp_path,8791,collect=False).state.monitor
    assert all(not c["review"]["eligible"] for c in restored.snapshot()["incidents"] if c.get("proposal"))


def test_post_restart_only_matching_host_samples_revalidate(tmp_path):
    app = create_app(tmp_path,8791,collect=False)
    m = app.state.monitor
    now = time()
    for i in range(3):
        m.detect("host","cpu",True,"CPU ≥ 90 %",dict(at=now-2+i,observed=95,threshold=90),{},3)
    restored = create_app(tmp_path,8791,collect=False).state.monitor
    item = restored.active["host","cpu"]
    assert not restored.review_state(item,time())["eligible"]
    restored.detect("host","ram",True,"RAM ≥ 90 %",dict(at=now,observed=96,threshold=90),{},3)
    assert not restored.review_state(item,time())["eligible"]
    restored.detect("host","cpu",True,"CPU ≥ 90 %",dict(at=now,observed=97,threshold=90),{},3)
    assert restored.review_state(item,time())["eligible"]
