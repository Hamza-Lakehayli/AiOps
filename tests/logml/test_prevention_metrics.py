from dataclasses import replace

import pytest

from logml.prevention_loop import Trial
from logml.prevention_metrics import aggregate, bootstrap_indices, outcome, pair
from logml.prevention_sim import WorkloadTape, run_passive


def fixture(onset=None, start=None):
    return dict(digest="a", instance="w", end=900, arrived=1, onset=onset, activations=int(start is not None),
                leases=[] if start is None else [dict(start=start, alert=start-30)])


def test_four_pairs_and_one_credit_only():
    rows = []
    for base, arm in [(fixture(400), fixture(None, 380)), (fixture(), fixture(400)),
                      (fixture(230), fixture(400)), (fixture(), fixture())]:
        rows.append(dict(**arm, pair=pair(base, arm), completed=0, pending=1, queue_area=5,
                         delays=[5], episodes=1, stalled_s=120, requests=0, failures=0, reserve_s=0, remaining_work=160))
    totals = aggregate(rows, bootstrap_indices(["x"]*4))
    assert totals["net_per_100"] == 0 and totals["later_stalls"] == 1
    assert totals["pairs"] == dict(early=1, mitigated=0, both=1, induced=1, neither=1)
    assert totals["cost_per_net_avoided_s"] is None and totals["completed_p50_p95"] is None
    assert pair(fixture(200), fixture(None, 201))["kind"] == "mitigated"
    with pytest.raises(ValueError):
        pair(fixture(200), fixture(None, 320))
    with pytest.raises(ValueError):
        pair(fixture(), dict(fixture(), digest="b"))


def test_dropped_jobs_and_mismatched_exposure_refused():
    tape = WorkloadTape((1, 2), bytes(150), False)
    trial = Trial("passive", tape.digest, run_passive(tape), [dict(event="closed", reserve_seconds=0)], [], 0)
    assert outcome(tape, trial)["queue_area"] == 295
    with pytest.raises(ValueError):
        outcome(replace(tape, arrivals=(1,)), trial)
    trial.state.queue.clear()
    with pytest.raises(ValueError):
        outcome(tape, trial)
