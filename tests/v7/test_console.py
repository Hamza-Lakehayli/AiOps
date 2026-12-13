from concurrent.futures import ThreadPoolExecutor
import json

from fastapi.testclient import TestClient

from ops7 import incidents,store
from ops7.api import create_app
from ops7.profile import Profile,digest


def test_scoped_workflow_conflicts_and_resync(tmp_path):
    actors = ["viewer","operator","operator2"]
    (tmp_path/"registry.json").write_text(json.dumps({"credentials":{a:digest(a) for a in actors}}))
    app = create_app(profile=Profile(tmp_path,tmp_path,"unused","observe"))
    decision = dict(family="checkout_errors",state="confirmed",tick=100,onset=70,transaction_ref="secret")
    with store.connect(app.state.path,write=True) as db:
        local = incidents.reduce_incident(db,"pilot/lab","checkout",decision,101)
        foreign = incidents.reduce_incident(db,"another/lab","checkout",decision,101)
    url = "/v1/incidents/"+local["id"]
    body = dict(revision=1,idempotency_key="request-001",state="acknowledged")
    def auth(name):
        return {"authorization":"Bearer "+name}
    with TestClient(app,base_url="http://localhost") as c:
        assert c.get(url).status_code==401
        assert c.get("/v1/incidents/"+foreign["id"],headers=auth("viewer")).status_code==404
        assert "secret" not in c.get(url,headers=auth("viewer")).text
        assert c.post(url+"/transition",headers=auth("viewer"),json=body).status_code==403
        assert c.post(url+"/transition",headers=auth("operator")|{"origin":"https://foreign"},json=body).status_code==403
        def attempt(name):
            return c.post(url+"/transition",headers=auth(name),json=body).status_code
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(attempt,actors[1:]))==[200,409]
        timeline = c.get(url+"/timeline?after=999",headers=auth("viewer")).json()
        assert timeline["resync_required"] and len(timeline["events"])==2
        assert len(timeline["snapshot"])==1 and timeline["snapshot"][0]["state"]=="acknowledged"
