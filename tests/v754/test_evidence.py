from copy import deepcopy

import pytest

from lab7.replay import simulate
from lab7.workloads import Recipe, generate
from lab754 import evaluate, metrics, recovery, report


def test_reject_extra_orders_and_unbilled_capacity_even_on_false_page():
    tape = generate(Recipe("train", "steady", 0, 84, 1600, True))
    effect = recovery.compare(tape, simulate(tape), [], 1581, [], [], None, set(), 0)
    record = dict(pages={evaluate.DELAY:[1581]}, notices={"short":[]})
    row = dict(recovery=effect, v753=record, v754=record)
    recipe = dict(reserve_available=True)
    report.verify_service(row, [], recipe)
    for key, forged in (("cost_s", 1), ("completed", len(tape.offers)+1), ("extra", 1), ("start", 1521)):
        altered = deepcopy(row)
        altered["recovery"]["arms"]["predictive"][key] = forged
        with pytest.raises(ValueError):
            report.verify_service(altered, [], recipe)


def test_faster_mean_cannot_hide_relapse_or_late_orders():
    active = dict(extra=1, completed=500, restricted_s=400, late_jobs=90)
    effect = dict(status=dict(paired=80), contrasts=dict(passive=dict(reduction=.33)), offered=500,
                  arms=dict(predictive=active, extended=dict(restricted_s=430, late_jobs=75)))
    assert set(metrics.service_failures(effect)) == {"recurrence", "customer_outcome"}
    active.update(extra=0, late_jobs=75)
    assert not metrics.service_failures(effect)
    effect["status"]["paired"] = 49
    assert metrics.service_failures(effect) == ["recovery_support"]


def test_missing_or_duplicate_cohorts_refused():
    assert len(metrics.failures({})) == 4
    with pytest.raises(ValueError):
        metrics.group([dict(key="k", profile="cpu", split="shock", stress=False)]*1200, "shock", False)
