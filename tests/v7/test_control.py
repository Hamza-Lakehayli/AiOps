import json

from fastapi.testclient import TestClient

from ops7 import incidents,store
from ops7.api import create_app
from ops7.profile import Profile,digest


def test_no_control_bypass_emergency_and_idempotent_retry(tmp_path):
    users = ("standby","operator","approver","viewer","source-orders","admin")
    (tmp_path/"registry.json").write_text(json.dumps({"credentials":{a:digest(a) for a in users}}))
    cfg = Profile(tmp_path,tmp_path,"unused","observe")
    app = create_app(profile=cfg)
    with store.connect(app.state.path,write=True) as db:
        case = incidents.reduce_incident(db,"pilot/lab","checkout",
                    dict(family="fulfilment_delay",state="confirmed",tick=60,onset=0),60)
    url = "/v1/incidents/"+case["id"]
    def auth(name):
        return {"Authorization":"Bearer "+name}
    body = dict(revision=1,idempotency_key="request_1",reason="review")
    with TestClient(app,base_url="http://localhost") as c:
        for name in ("viewer","admin","source-orders","standby"):
            assert c.post(url+"/request",headers=auth(name),json=body).status_code==403
        invalid = c.post(url+"/request",headers=auth("operator"),json=body|{"duration":"secret-canary"})
        assert invalid.status_code==422 and "secret-canary" not in invalid.text
        assert c.post(url+"/request",headers=auth("operator"),json=body).status_code==409
        assert c.get(url+"/proposal",headers=auth("viewer")).json()["denied"]=="not_qualified"
        for _ in range(2):
            assert c.post("/v1/control/disable",headers=auth("admin"),json=body).json()=={"disabled":True}
        assert c.post("/internal/standby/claim",headers=auth("standby"),json={"session":"1"*32}).json()=={"grant":None}
    with TestClient(create_app(profile=cfg),base_url="http://localhost") as c:
        assert c.get(url+"/proposal",headers=auth("viewer")).json()["disabled"]


def test_separate_approval_and_lost_response_do_not_reapply(tmp_path,monkeypatch):
    from ops7 import control,policy,runtime
    from .test_policy import example
    from types import SimpleNamespace
    users = ("operator","approver","standby")
    (tmp_path/"registry.json").write_text(json.dumps({"credentials":{a:digest(a) for a in users}}))
    cfg = Profile(tmp_path,tmp_path,"unused","recommend")
    app = create_app(profile=cfg)
    runtime.initialize(app.state.path)
    gate = policy.Qualification("test",(),False,"drain",1)
    monkeypatch.setattr(control,"gate_for",lambda _:gate)
    monkeypatch.setattr(control,"time",SimpleNamespace(time=lambda:102))
    with store.connect(app.state.path,write=True) as db:
        db.execute("INSERT INTO runtime_state VALUES('pilot/lab',100,'{}',?)",(json.dumps(example()),))
        control._forecast_case(db,gate,example(),102,"recommend",True)
    app.state.last_contact=101
    with TestClient(app,base_url="http://localhost") as c:
        def command(role,path):
            return c.post(path,json=dict(revision=1,idempotency_key="test-"+role,reason="review"),
                          headers={"authorization":"Bearer "+role})
        request = command("operator","/v1/incidents/forecast-100/request").json()
        url = "/v1/actions/"+request["id"]+"/approve"
        assert command("operator",url).status_code==403
        first = command("approver",url).json()
        assert first["state"]=="scheduled" and "permit" not in first
        assert command("approver",url).json()==first


def test_claim_renew_and_revoke_on_unavailable_observer(tmp_path,monkeypatch):
    """Use only synthetic state in a test profile; no shop or broker is involved."""
    from ops7 import control,policy,runtime,leases,audit
    from .test_policy import example
    from types import SimpleNamespace
    import hmac

    (tmp_path/"registry.json").write_text(json.dumps({"credentials":{"standby":digest("fixture")}}))
    (tmp_path/"receipt-signing").write_text("test-only")
    cfg=Profile(tmp_path,tmp_path,"unused","recommend")
    app=create_app(profile=cfg)
    runtime.initialize(app.state.path)
    gate=policy.Qualification("test",(),False,"drain",1)
    monkeypatch.setattr(control,"gate_for",lambda _:gate)
    monkeypatch.setattr(control,"time",SimpleNamespace(time=lambda:132))
    now=example(130)
    now["forecast"]=example()["forecast"]
    with TestClient(app,base_url="http://localhost") as c:
        with store.connect(app.state.path,write=True) as db:
            db.execute("INSERT INTO runtime_state VALUES('pilot/lab',130,'{}',?)",(json.dumps(now),))
            control._forecast_case(db,gate,example(),102,"recommend",True)
            action=leases.request(db,gate,example(),"forecast-100",1,"operator","request-1",102,True,"recommend")
            leases.approve(db,gate,example(),action["id"],"approver",102,True,"recommend")
        def exchange(command,**fields):
            return c.post("/internal/standby/"+command,headers={"authorization":"Bearer fixture"},
                          json={"session":"a"*32,**fields})
        assert exchange("claim").json()["grant"] is None
        summary=dict(at=131,available=1,completed=11,pending=10,error_rate=0,latency_ms=120)
        tag=hmac.digest(b"test-only",store.encode(summary),"sha256").hex()
        witness=tmp_path/"witness.json"
        witness.write_text(json.dumps(dict(tag=tag,summary=summary)))
        grant=exchange("claim").json()["grant"]
        assert grant["expires"]==432
        identity=dict(permit=grant["permit"],epoch=grant["epoch"])
        assert exchange("renew",session="b"*32,**identity).status_code==409
        assert exchange("renew",**identity).json()["grant"]==grant
        witness.unlink()
        assert exchange("renew",**identity).json()["grant"] is None
        assert exchange("renew",**identity).status_code==409
        with store.connect(app.state.path) as db:
            assert leases.get(db,action["id"])["reason"]=="inconclusive"
            audit.verify(db)
