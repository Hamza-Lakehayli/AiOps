from pathlib import Path

import pytest

from ops84.policy import compile_policy
from ops86.agent import projection
from ops86.forecasts import Forecasts
from ops86.monitor import Monitor


@pytest.mark.parametrize("values",[
    list(enumerate([50,60,70,75,89,84,80],start=0)),
    [(0,50),(0,55),(0,56),(5,73),(5,77),(5,80)],
    [(0,50),(1,52),(2,53),(10,60),(11,70),(12,75)],
    [(0,50),(1,52),(2,53),(3,55),(4,58),(5,60),(6,59)],
])
def test_unreliable_trend_abstains(values):
    assert projection([(t*2,v) for t,v in values],"cpu",90,values[-1][0]*2) is None


def test_fresh_ramp_watch_and_approval_then_intervening_breach(tmp_path):
    f = Forecasts(tmp_path/"db",0)
    points = []
    for t in range(0,32,2):
        points.append(dict(at=t,cpu=50+t/2))
        f.update([("host","machine",points,"cpu",90)],t)
        assert bool(f.active)==(t>=10)
        if t>=10:
            watch, = f.active.values()
            assert bool(watch.get("proposal"))==(t>=30)
    points.extend([dict(at=30,cpu=92),dict(at=30,cpu=55)])
    f.update([("host","machine",points,"cpu",90)],31)
    assert not f.active and f.history[0]["outcome"]=="crossed"
    assert f.outlooks[0]["value"]==55 and f.outlooks[0]["samples"]==16


@pytest.mark.parametrize("operator,equal_outcome", [(">","withdrawn"),(">=","crossed")])
def test_dispatch_boundary_and_inclusive_control(tmp_path,operator,equal_outcome):
    now = 1800000000
    monitor = Monitor(tmp_path,18790,lambda:now)
    policy = compile_policy([Path("knowledge/cold-start/dispatch.md")],"dev/test/local/dispatch")
    cpu, = [r for r in policy["checks"] if r["metric"]=="cpu"]
    assert cpu["breach"]==">"
    cpu["breach"] = operator
    monitor.register("test","Dispatch",None,policy)
    app = monitor.apps["test"]
    app.learner.clock = app.learner.journal.clock = monitor.clock
    for i,v in enumerate([.60,.65,.70,.75,.80,.85,.90,.91]):
        now += 2
        cold = monitor.ingest(app,dict(namespace=policy["namespace"],service="routing",version="v3",
                                       at=now,id=str(i),cpu_ratio=v))
        monitor.update_predictions()
        outlook, = [s for s in monitor.forecasts.outlooks if s["field"]=="cpu_ratio"]
        metric, = cold["evidence"].values()
        assert (outlook["state"]=="reached")==metric["breach"]
        if v==.85:
            assert outlook["state"]=="imminent"
    item, = monitor.forecasts.history
    assert item["outcome"]==equal_outcome and item["comparator"]==operator
