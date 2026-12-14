from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import time

from fastapi.testclient import TestClient
import pytest

from lab9 import sandbox
from lab9.demo import workspace
from ops84.policy import compile_policy
from ops86.server import create_app
from ops9.policy import Pressure, project, select

BASE = "http://127.0.0.1:8793"
HEADERS = {"X-AiOps":"live"}


def test_lab_is_absent_by_default_and_never_accepts_a_target(tmp_path):
    web = create_app(tmp_path/"ops",8793,collect=False)
    with TestClient(web,base_url=BASE,headers=HEADERS) as client:
        assert client.get("/api/live").json()["sandbox"] is None
        assert client.post("/api/lab/queue",json={"scenario":"pressure"}).status_code==404
    with TestClient(workspace(tmp_path/"trial",collect=False),base_url=BASE,headers=HEADERS) as client:
        path = "/api/lab/queue"
        assert client.post(path,json={"scenario":"pressure","target":"shop"}).status_code==422
        assert client.post(path,json={"scenario":"pressure"},headers={"Origin":"https://other.test"}).status_code==403
        harmless = client.post(path,json={"scenario":"benign"}).json()["current"]
        assert harmless["state"]=="abstained" and not harmless["claims"]
        assert client.post(path+"/"+harmless["id"],json={"decision":"approved"}).status_code==409
        current = client.post(path,json={"scenario":"pressure"}).json()["current"]
        assert client.post(path,json={"scenario":"pressure"}).status_code==409
        assert client.post(path+"/"+current["id"],json={"decision":"declined"}).json()["current"]["state"]=="declined"
        assert client.post(path+"/"+current["id"],json={"decision":"approved"}).status_code==409


def test_expired_decision_cannot_start_reserve(monkeypatch):
    lab = sandbox.Sandbox()
    uid = lab.propose("pressure")["current"]["id"]
    monkeypatch.setattr(sandbox,"monotonic",lambda:lab.expires)
    with pytest.raises(ValueError):
        lab.decide(uid,"approved")
    assert lab.snapshot()["current"]["state"]=="expired" and lab.thread is None


def test_single_approval_stop_and_no_resumed_claims(monkeypatch):
    monkeypatch.setattr(sandbox,"JOB_SECONDS",.012)
    monkeypatch.setattr(sandbox,"DEADLINE",.6)
    lab = sandbox.Sandbox()
    uid = lab.propose("pressure")["current"]["id"]
    def approve(_):
        try:
            lab.decide(uid,"approved")
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(approve,range(2)))==1
    lab.decide(uid,"stop")
    lab.thread.join(6)
    item = lab.snapshot()["current"]
    assert item["rollback"]=="operator_stop" and item["state"]=="rolled_back"
    assert item["claims"]==0 and item["outcome"]["verified"]
    assert not item["authority"]


def test_witness_refuses_duplicate_or_bad_work():
    witness = sandbox.Witness(1)
    witness.receive("passive",0,sandbox.task(0),1)
    witness.receive("trial",0,sandbox.task(0),.5)
    assert witness.verify(.75)["saved"]==1
    witness.receive("trial",0,"wrong",.8)
    assert not witness.verify(.75)["verified"] and witness.verify(.75)["saved"] is None


def test_three_distinct_windows_scope_and_stale_estimate(tmp_path):
    web = create_app(tmp_path,8793,collect=False)
    m = web.state.monitor
    namespace = "studio/lab/export/renderer"
    policy = compile_policy([Path("knowledge/cold-start/renderer.md")],namespace)
    m.register("export","Export",None,policy)
    now = time()
    m.clock = lambda:now
    event = dict(service="rendu",namespace=namespace,version="v3",id="0",at=now-9,queue_depth=45,
                 oldest_age_s=35,queue_window=dict(seconds=5,arrivals=10,completed=5,reserve_per_s=2))
    with TestClient(web,base_url=BASE,headers=HEADERS) as client:
        def send(**updates):
            return client.post("/api/apps/export/events",json={**event,**updates})
        for change in (dict(service="exports",version="v4"),dict(namespace="other"),dict(at=now-25),
                       dict(queue_window={}),dict(exclude=["synthetic"]),dict(version="v2")):
            assert send(**change).status_code==422
        assert send().status_code==200
        assert send().status_code==422
        assert send(id="1",at=now-5,queue_depth=48,oldest_age_s=39).status_code==200
        assert not m.snapshot()["reserve_estimates"]
        assert send(id="2",at=now-1,queue_depth=52,oldest_age_s=43).status_code==200
        plan, = m.snapshot()["reserve_estimates"]
        assert plan["eta"]==47 and plan["assisted_depth"]<plan["passive_depth"] and not plan["authority"]
        assert plan["ref"] in policy["references"] and not m.active
        now += 11
        assert not m.snapshot()["reserve_estimates"]


def test_unknown_or_unsupported_capacity_abstains():
    p = Pressure(9,3,2,1)
    assert project(p,30,0,40) is None
    assert not project(p,30,2,2)["admissible"]
    assert select({},p)=="passive"
    assert select({p.band:dict(choice="staged",pairs=7)},p)=="passive"
    assert select({p.band:dict(choice="unknown",pairs=25)},p)=="passive"


@pytest.mark.parametrize("scenario,lease,reason",[("pressure",3,"drained"),("stall",3,"no_progress"),
                                                 ("pressure",.12,"lease_expired")])
def test_worker_retires_without_browser_and_all_claims_are_reconciled(monkeypatch,scenario,lease,reason):
    monkeypatch.setattr(sandbox,"JOB_SECONDS",.012)
    monkeypatch.setattr(sandbox,"SETUP",.04)
    monkeypatch.setattr(sandbox,"DEADLINE",.95)
    monkeypatch.setattr(sandbox,"LEASE",lease)
    lab = sandbox.Sandbox()
    uid = lab.propose(scenario)["current"]["id"]
    lab.decide(uid,"approved")
    lab.thread.join(8)
    item = lab.snapshot()["current"]
    assert not lab.thread.is_alive() and item["rollback"]==reason and item["cost_s"]<=lease
    assert item["outcome"]["verified"] and item["reserve_done"]==item["claims"]
    assert item["progress"]=={"passive":100,"trial":100}
    assert not item["authority"]
    lab.close()
