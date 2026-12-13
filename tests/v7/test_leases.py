from concurrent.futures import ThreadPoolExecutor
import pytest

from ops7 import incidents,leases,store,audit
from ops7.policy import Qualification
from .test_policy import example


@pytest.fixture
def queue(tmp_path):
    path = tmp_path/"demo.db"
    incidents.initialize(path)
    leases.initialize(path)
    with store.connect(path,write=True) as db:
        case = incidents.reduce_incident(db,"pilot/lab","checkout",
                 dict(tick=90,state="confirmed",family="fulfilment_delay",onset=30),90)
    return path,case["id"],Qualification("digest",(),False,"drain",1)


def schedule(queue,t):
    path,case,gate = queue
    with store.connect(path,write=True) as db:
        a = leases.request(db,gate,example(t),case,1,"operator",str(t),t+1,True,"recommend")
        return leases.approve(db,gate,example(t),a["id"],"approver",t+1,True,"recommend")


def claim(queue,t):
    path,_,gate = queue
    s = example(t+30)
    s["forecast"]=example(t)["forecast"]
    with store.connect(path,write=True) as db:
        return leases.claim(db,gate,s,t+31,"recommend")


def test_race_expiry_and_budget(queue):
    path,case,gate = queue
    first = schedule(queue,100)
    with ThreadPoolExecutor(2) as pool:
        assert sum(bool(r) for r in pool.map(lambda _:claim(queue,100),range(2)))==1
    with store.connect(path,write=True) as db:
        leases.reconcile(db,431)
        assert leases.get(db,first["id"])["reason"]=="expired"
    with pytest.raises(store.Refusal):
        schedule(queue,699)
    schedule(queue,700)
    assert claim(queue,700)["epoch"]==2
    with store.connect(path,write=True) as db:
        leases.reconcile(db,1031)
    with pytest.raises(store.Refusal):
        schedule(queue,1300)
    assert schedule(queue,3700)["epoch"]==3
    with store.connect(path,write=True) as db:
        leases.reconcile(db,3710,restart=True)
    assert claim(queue,3700) is None


def test_no_self_approval_or_recovery_after_tampering(queue):
    path,case,gate = queue
    with store.connect(path,write=True) as db:
        action=leases.request(db,gate,example(),case,1,"operator","id",101,True,"recommend")
    with pytest.raises(store.Refusal), store.connect(path,write=True) as db:
        leases.approve(db,gate,example(),action["id"],"operator",102,True,"recommend")
    with store.connect(path,write=True) as db:
        db.execute("UPDATE actions SET state='scheduled'")
    with pytest.raises(ValueError), store.connect(path) as db:
        audit.verify(db)
