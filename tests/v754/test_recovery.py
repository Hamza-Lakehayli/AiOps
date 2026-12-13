from dataclasses import replace

import pytest

from lab7.replay import simulate
from lab7.workloads import Recipe, generate
from lab754 import recovery


def test_equal_cost_controls_and_fifo_parity():
    tape = generate(Recipe("train", "slow_worker", 0, 41, 1800, True))
    baseline = simulate(tape)
    run, _ = recovery.serve(tape.recipe, baseline, 2451, (300, 0))
    assert run.finishes == simulate(tape, [(2451, 2751)]).finishes
    for plan in ((600, 1), (0, 60), (301, 301)):
        with pytest.raises(ValueError):
            recovery.serve(tape.recipe, baseline, 2451, plan)
    aggressive, _ = recovery.serve(tape.recipe, baseline, 2451, (300, 300))
    assert aggressive.finishes != run.finishes


def test_release_needs_sustainable_primary_and_observed_stability():
    tape = generate(Recipe("train", "steady", 0, 5, 1800, True))
    base = simulate(tape)
    run, primary = recovery.serve(tape.recipe, base, 1501, (480, 120))
    assert recovery.stable_stop(run, primary, 1501, (480, 120), set()) == 1711
    assert recovery.stable_stop(run, primary, 1501, (480, 120), {1700}) > 1711
    slow = [(t, 1.4) for t, _ in primary]
    assert recovery.stable_stop(run, slow, 1501, (480, 120), set()) == 1981


def test_failed_capacity_is_charged_and_no_page_cannot_start():
    recipe = Recipe("train", "steady", 0, 43, 2000, True)
    tape = generate(replace(recipe, reserve_available=False))
    base = simulate(tape)
    notices = [(1301, "near")]
    snapshot = recovery.Pressure(330, 3.2, 1.8)
    results = recovery.compare(tape, base, [], 1451, [], notices, snapshot, set(), 330)
    arms = results["arms"]
    assert arms["v753"]["start"] == 1481 and arms["predictive"]["start"] == 1451
    assert arms["extended"]["cost_s"] == arms["aggressive"]["cost_s"] == arms["staged"]["cost_s"] == 600
    assert all(a["delay_s"] == arms["passive"]["delay_s"] for a in arms.values())
    assert all(a["reason"] == "unavailable" for k,a in arms.items() if k != "passive")
    no_page = recovery.compare(tape, base, [], None, [], notices, None, set(), 0)
    assert no_page["arms"]["predictive"]["setup_s"] == 30
    assert not any(a["starts"] for a in no_page["arms"].values())
