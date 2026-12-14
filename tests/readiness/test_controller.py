from concurrent.futures import ThreadPoolExecutor

from lab_readiness.controller import Controller
from lab_readiness.worker import Queue
from lab_readiness.workloads import offers,verify


def point(t):
    return dict(depth=20+t//2,age=10+t*.5,arrivals=7,completed=5,reserve_done=0,late=False)


def test_monitor_only_offer_single_use_and_stall(tmp_path):
    c = Controller(tmp_path)
    for t in (5,10,15):
        c.observe(t,point(t))
    assert c.offer and not c.decide(("other",),15,True)
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(lambda _:c.decide(c.offer,15,True),range(2)))==1
    for t in range(20,60,5):
        c.observe(t,point(t))
    assert c.activation==45 and c.withdrawal==55 and c.reason=="no_progress"
    assert not c.decide(c.offer,55,True)


def test_gap_wrong_scope_refusal_and_depletion(tmp_path):
    for i,change in enumerate(["gap","capacity","version","empty","decline","expiry"]):
        c = Controller(tmp_path/str(i))
        for t in (5,10,15):
            c.observe(t,point(t))
        assert c.offer
        if change=="decline":
            assert not c.decide(c.offer,15,False)
        elif change=="expiry":
            assert not c.decide(c.offer,26,True)
        else:
            p = None if change=="gap" else dict(point(20),depth=0,age=0) if change=="empty" else point(20)
            c.observe(20,p,version="v2" if change=="version" else "v3",capacity=0 if change=="capacity" else 1)
        assert not c.decide(c.offer,20,True)


def test_no_claim_after_stop_and_inflight_finishes():
    q = Queue()
    jobs = offers("sustained",2100)[75:85]
    q.advance(126,jobs[:6])
    q.active=True
    q.claim(126)
    q.active=False
    q.advance(150,jobs[6:])
    assert verify(jobs,q.receipts)["completed"]==10 and q.reserve_done==1
