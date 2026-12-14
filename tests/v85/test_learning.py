import json
from pathlib import Path
import sqlite3

import pytest

from ops84.policy import compile_policy
from ops85.stream import Learner


@pytest.fixture
def session(tmp_path):
    source = Path("knowledge/cold-start/dispatch.md")
    policy = compile_policy([source], "lab/local/route/app")
    clock = [86400]
    return Learner(policy, tmp_path, lambda:clock[0]), clock


def minute(session, latency=100, count=20, flags=(), message="INFO request user Alice@example.org completed",
           status=200):
    session_obj, clock = session
    start = clock[0]
    for i in range(count):
        clock[0] = start+i*60/count
        result = session_obj.ingest(dict(namespace="lab/local/route/app", service="portal", version="v2",
                                         at=clock[0], id=f"customer-99-{clock[0]}", duration_ms=latency,
                                         trace="customer-99", status=status, message=message, exclude=list(flags)))
        assert result["cold"]["status"] != "rejected"
    clock[0] = start+60
    item, = session_obj.close()
    return item


def test_cold_baseline_eligibility_novelty_and_seasons(session):
    learner, clock = session
    one = minute(session)
    assert one["comparison"]["support"] == 0 and one["phase"] == "pending"
    assert minute(session)["comparison"]["support"] == 0
    learner.journal.review(one["ref"], "healthy")
    for _ in range(7):
        learner.journal.review(minute(session)["ref"], "healthy")
    slow = minute(session, latency=400)
    assert slow["comparison"]["deviations"] == ["duration_ms"]
    assert not slow["window"]["breaches"]
    with pytest.raises(ValueError):
        learner.journal.review(slow["ref"], "healthy")
    changed = minute(session, message="INFO request user new-user-112 completed")
    assert changed["phase"] == "pending"
    unusual = minute(session, message="INFO request retry")
    assert unusual["comparison"]["novelty"]["templates"] == ["info request retry"]
    assert minute(session, count=60)["comparison"]["support"] == 0
    clock[0] += 21600
    assert not minute(session)["comparison"]["ready"]
    for private in ("Alice", "example.org", "customer-99", "new-user-112"):
        assert private not in json.dumps(learner.journal.inspect(True))
        assert private.encode() not in learner.journal.path.read_bytes()


def test_exclusion_and_missing_readings_never_accepted(session):
    learner, _ = session
    for opts in (dict(count=3), dict(status=503), dict(latency=1100), dict(message="ERROR timeout"),
                 *(dict(flags=[flag]) for flag in ("gap","incident","synthetic","maintenance","deployment","uncertain"))):
        summary = minute(session, **opts)
        assert summary["phase"] == "excluded"
        with pytest.raises(ValueError):
            learner.journal.review(summary["ref"], "healthy")
    assert learner.journal.inspect()["revision"] == 0


def test_feedback_is_not_ground_truth_until_confirmed_and_rollback_is_bound(session):
    learner, _ = session
    for i in range(3):
        item = minute(session, status=503)
        assert item["shadow"]["cause"] is None
        learner.journal.review(item["ref"], "incident", incident=f"incident-{i}", proposal="network_delay")
        assert learner.journal.inspect()["feedback"][-1]["cause"] is None
        learner.journal.confirm(item["ref"], "storage_contention", "rollback", "recovered")
        with pytest.raises(ValueError):
            learner.journal.confirm(item["ref"], "other")
    later = minute(session, status=503)
    assert later["shadow"]["cause"] == "storage_contention" and not later["authority"]
    with pytest.raises(sqlite3.IntegrityError):
        learner.journal.review(later["ref"], "incident", incident="incident-0", proposal="pool_pressure")
    with pytest.raises(ValueError):
        learner.journal.rollback(2)
    assert learner.journal.rollback(3) == 4
    assert minute(session, status=503)["shadow"]["cause"] is None
    learner.journal.forget(later["ref"])
    assert later["ref"] not in str(learner.journal.inspect(True))


def test_restart_scope_reset_and_partial_eof(session, tmp_path):
    learner, clock = session
    learner.journal.review(minute(session)["ref"], "healthy")
    restarted = Learner(learner.base.policy, tmp_path, lambda:clock[0])
    assert minute((restarted,clock))["comparison"]["support"] == 1
    assert restarted.ingest(dict(namespace="lab/local/route/app", service="portal", version="v8",
                                 id="x", at=clock[0], status=200))["cold"]["reason"] == "version"
    with pytest.raises(ValueError):
        Learner(dict(learner.base.policy, namespace="private/test/a/b"), tmp_path)
    with pytest.raises(ValueError):
        restarted.journal.reset("bad")
    restarted.journal.reset(learner.base.ref)
    assert not restarted.journal.inspect(True)["windows"]
    assert minute((restarted,clock))["comparison"]["support"] == 0
    restarted.ingest(dict(namespace="lab/local/route/app", service="portal", version="v2",
                          id="x", at=clock[0], status=200))
    assert not restarted.close()


def test_late_record_breaks_training_and_prevents_historical_replay(session):
    learner, clock = session
    start = clock[0]
    for i in range(20):
        clock[0] = start+i*3
        event = dict(namespace="lab/local/route/app", service="portal", version="v2",
                     id=str(i), at=clock[0]-(4 if i == 10 else 0), status=200, duration_ms=100)
        learner.ingest(event)
    clock[0] += 3
    summary, = learner.close()
    assert "out_of_order" in summary["window"]["exclusions"]
    with pytest.raises(ValueError):
        learner.journal.record(summary["window"])
