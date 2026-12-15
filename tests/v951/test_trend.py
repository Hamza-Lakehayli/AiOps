from lab951.study import ARMS,LEASE,score,simulate
from ops86.forecasts import Forecasts
from ops951.trend import estimate


def test_fresh_prefix_and_contradictions():
    series = [(t,40+t) for t in range(0,30,2)]
    risk = estimate(series,110,28)
    assert risk["margin_s"]==12 and risk["state"]=="margin" and not risk["authority"]
    assert estimate(series,90,28)["state"]=="late"
    assert estimate(series,110,39)["state"]=="stale"
    assert estimate(series[:5]+series[11:],110,28)["state"]=="gap"
    assert estimate(series+[(28,72)],110,28)["state"]=="ambiguous"
    assert estimate(series+[(30,50)],110,30)["state"]=="reversal"


def test_shadow_cannot_create_a_proposal_or_use_excluded_values(tmp_path):
    store = Forecasts(tmp_path/"forecast.sqlite",0)
    points = [dict(at=i,cpu=40+i,excluded=True) for i in range(30)]
    store.update([("host","cpu",points,"cpu",90)],29)
    assert store.outlooks[0]["shadow"]["state"]=="stale"
    assert all(not f.get("proposal") and not f["authority"] for f in store.active.values())
    for p in points:
        p["excluded"] = False
    store.update([("host","cpu",points,"cpu",90)],29)
    assert store.outlooks[0]["shadow"]["state"]=="late"
    assert all("shadow" not in f for f in store.active.values())


def test_future_gap_and_setup_are_not_credited():
    rows = [(i,i,True) for i in range(100)]
    counts,margin = score(rows,[30,40,50])
    assert counts["useful"]==1 and counts["repeated"]==2 and margin==30
    assert score(rows,[60])[0]["late"]==1
    gap = [(i,i,i<50 or i>65) for i in range(100)]
    assert score(gap,[30])[0]["censored"]==1


def test_finite_reserve_and_no_response_when_unavailable():
    offers = [13]*240
    passive = simulate(offers,"passive",True)
    for arm in ARMS:
        unavailable = simulate(offers,arm,False)
        assert unavailable["late"]==passive["late"] and unavailable["starts"]==0
        trial = simulate(offers,arm,True)
        assert trial["completed"]==3120 and trial["worker_s"]<=LEASE
        if arm!="passive":
            assert trial["starts"]==1 and trial["late"]<passive["late"]
