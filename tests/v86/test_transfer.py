from copy import deepcopy

import pytest

from lab86 import score, study
from lab86.inspect_trial import replay


def fixture():
    rows = [dict(kind="ready", smoke=False, versions={"external_route":False})]
    n = 0
    for i,treatment in enumerate(score.SCHEDULE):
        start = 86400+i*60
        part = []
        for j in range(24):
            t = start+j*2.5+.2
            n += 1
            if treatment.startswith("burst") and j == 2:
                n += 110 if treatment.endswith("long") else 5
            values = {name:{k:200 if k == "status" else 0 for k in fields} for name,fields in score.METRICS.items()}
            part.append(dict(at=t, issued=t, measured=dict.fromkeys(values,t), metrics=values,
                             accepted=n, committed=n-1, cache_hit=True))
        rows.append(dict(kind="window", index=i, start=start, samples=part, reconciled=n))
    return [*rows, dict(kind="cost")]


def test_empty_readings_cannot_infer_controller_labels():
    policy = study.compile_policy([study.DOC], study.NAMESPACE)
    log = fixture()
    result = score.evaluate(policy, log)
    assert result["reviewed"] == dict.fromkeys(score.SERVICES, 9)
    assert result["all_services"]["combined"]["abstained"] == 4
    assert result["accepted"] == 547 and result["decision"] == "hold"
    for event in score.events(policy, log[1]["samples"]):
        assert set(event) == {"namespace", "service", "version", "id", "at", *score.METRICS[event["service"]]}


def test_reject_timing_leak_incomplete_receipts_or_egress():
    original = fixture()
    for alter in (lambda rows:rows[0]["versions"].update(external_route=True),
                  lambda rows:rows[1].update(reconciled=1),
                  lambda rows:rows[3]["samples"][0]["metrics"]["db"].update(treatment="db_long"),
                  lambda rows:rows[10]["samples"][1].update(at=0),
                  lambda rows:rows[2]["samples"].pop()):
        changed = deepcopy(original)
        alter(changed)
        with pytest.raises(ValueError):
            score.validate(changed)


def test_rank_in_detector_time_and_keep_false_controls():
    observed = dict(cold={"vote":5.90, "redis":5.91}, combined={"vote":5.90,"redis":5.91,"db":60})
    row = score.classify(observed, "queue_long", 5.2)
    assert row["cold"]["top3"] and not row["cold"]["first"] and row["cold"]["delay_s"] == .71
    summary = score.summary([row, score.classify(observed,"db_short",5.2)])
    assert summary["combined"]["false_windows"] == 1
    assert summary["combined"]["false_service_minutes"] == 3


def test_inspector_separates_slow_sql_from_an_unproven_root_cause():
    policy = study.compile_policy([study.DOC], study.NAMESPACE)
    window = fixture()[1]
    window["samples"][2]["metrics"]["db"]["duration_ms"] = 650
    report = replay(policy, window["samples"], window["start"])
    assert set(report["alerts"]) == {"db"}
    db = report["alerts"]["db"]
    assert db["mechanism"] is None
    assert db["checks"][0]["threshold"] == 350
    assert db["checks"][0]["sources"][0]["statement"] == "Request timeout: 350 ms"
    assert not report["authority"]
