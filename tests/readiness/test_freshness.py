from pathlib import Path

import pytest

from ops84.policy import compile_policy
from ops86.monitor import Monitor


@pytest.mark.parametrize("updates,result", [
    ([15],"eased"),([501,420],"crossed"),([420],"approved"),([15],"declined")
])
def test_review_checks_accepted_samples_before_next_tick(tmp_path,updates,result):
    now = 1800000000
    m = Monitor(tmp_path,18790,lambda:now)
    app = m.apps["aiops"]
    app.learner.clock = app.learner.journal.clock = m.clock
    def sample(value):
        m.ingest(app,dict(service="http",namespace=app.policy["namespace"],version="v1",at=now,
                          id=str(now),status=200,duration_ms=value))
    for value in range(250,411,10):
        now += 2
        sample(value)
        m.update_predictions()
    f, = m.snapshot()["forecasts"]
    assert f["review"]["eligible"]
    for value in updates:
        now += 1
        sample(value)
    assert not m.snapshot()["forecasts"][0]["review"]["eligible"]
    if result in ("approved","declined"):
        review = m.decide(f["id"],result)
        assert review["state"]==result and not review["authority"]
    else:
        with pytest.raises(ValueError):
            m.decide(f["id"],"approved")
        assert m.forecasts.history[0]["outcome"]==result
    with pytest.raises(ValueError):
        m.decide(f["id"],"approved")


def test_unwindowed_progress_withdraws_until_three_new_windows(tmp_path):
    now = 1800000000
    m = Monitor(tmp_path,18790,lambda:now)
    policy = compile_policy([Path("knowledge/cold-start/renderer.md")],"studio/lab/export/renderer")
    m.register("renderer","Renderer",None,policy)
    app = m.apps["renderer"]
    app.learner.clock = app.learner.journal.clock = m.clock
    def send(uid,age=0,**fields):
        return m.ingest(app,dict(service="rendu",namespace=policy["namespace"],version="v3",
                                 id=uid,at=now-age,**fields))
    def window(i,lag=0):
        return send(str(now-lag),lag,queue_depth=[45,48,52][i],oldest_age_s=35+4*i,
                    queue_window=dict(seconds=5,arrivals=10,completed=5,reserve_per_s=2))
    for i in range(3):
        now += 3
        window(i)
    send("unrelated",cpu_ratio=.5)
    assert send("invalid",queue_depth=-1)["status"]=="rejected"
    app.planner.invalidate("other",now)
    assert m.snapshot()["reserve_estimates"][0]["depth"]==52
    now += 2
    send("empty",queue_depth=0,oldest_age_s=0)
    assert not m.snapshot()["reserve_estimates"]
    window(0,1)
    for i in range(3):
        now += 3
        window(i)
        assert bool(m.snapshot()["reserve_estimates"])==(i==2)
