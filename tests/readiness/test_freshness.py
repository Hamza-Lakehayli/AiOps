import pytest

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
