from copy import deepcopy
import os

import pytest

from lab94 import jobs
from lab94.study import verify


def test_restart_coalesces_missed_slots_and_never_checkpoints_errors(tmp_path,monkeypatch):
    attempts = []
    def publish(home,result):
        attempts.append(result["seal"])
        if len(attempts)==2:
            raise OSError("offline")
        return len(result["report"]["cards"])
    monkeypatch.setattr(jobs,"publish_batch",publish)
    assert jobs.run(tmp_path,now=0)["cards"]==27
    assert jobs.run(tmp_path,now=3599)["status"]=="current"
    with pytest.raises(OSError):
        jobs.run(tmp_path,now=10800)
    assert jobs.run(tmp_path,now=10800)["missed_slots"]==2
    assert jobs.run(tmp_path,now=10801)["status"]=="current"
    assert len(attempts)==3 and len(set(attempts))==1


def test_offline_failure_does_not_interrupt_live_detection(tmp_path,monkeypatch):
    from ops86.server import create_app
    app = create_app(tmp_path/"console",18940,collect=False)
    m = app.state.monitor
    target = m.apps["aiops"]
    def send(i):
        m.ingest(target,dict(namespace=target.policy["namespace"],id=str(i),service="http",
                            version="v1",at=m.clock(),duration_ms=750,status=503))
    def outage(*args):
        raise TimeoutError
    send(1)
    monkeypatch.setattr(jobs,"publish_batch",outage)
    with pytest.raises(TimeoutError):
        jobs.run(tmp_path/"jobs")
    send(2)
    case, = m.active.values()
    assert not case["authority"] and not case["resolved"]


real = pytest.mark.skipif(os.getenv("AIOPS_MLOPS94")!="1",reason="Isolated offline MLOps dependencies required")


@real
def test_pandera_rejects_batch_drift():
    import pandera.pandas as pa
    cards = verify()["report"]["cards"]
    jobs.validate(cards)
    for change in (dict(customer="private"),dict(authority=True),dict(task="unknown")):
        altered = deepcopy(cards)
        altered[0].update(change)
        with pytest.raises((pa.errors.SchemaError,pa.errors.SchemaErrors)):
            jobs.validate(altered)


@real
def test_real_tracker_partial_failure_prefect_retry_and_recovery(tmp_path,monkeypatch):
    monkeypatch.setenv("PREFECT_HOME",str(tmp_path/"prefect"))
    original = jobs.publish
    calls = []
    def interrupt(client,row):
        uid = original(client,row)
        calls.append(uid)
        if len(calls)==4:
            raise TimeoutError("lost acknowledgement after four committed runs")
        return uid
    monkeypatch.setattr(jobs,"publish",interrupt)
    def scheduled_job():
        return jobs.run(tmp_path,now=3600)
    assert jobs.scheduled(scheduled_job)()["cards"]==27
    assert len(calls)==31 and calls[:4]==calls[4:8]
    assert jobs.run(tmp_path,now=18000)["missed_slots"]==3
    assert jobs.run(tmp_path,now=18000,force=True)["cards"]==27
    assert len(set(calls))==27
    client = jobs.tracker(tmp_path)
    ids = [e.experiment_id for e in client.search_experiments() if e.name.startswith("aiops94-")]
    runs = client.search_runs(ids)
    assert len(ids)==4 and len(runs)==27
    assert all(r.info.status=="FINISHED" and r.data.tags["authority"]=="false" for r in runs)
    assert len(list((tmp_path/"reports").rglob("benchmark-summary.json")))==27
