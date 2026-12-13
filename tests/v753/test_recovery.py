from dataclasses import replace

import pytest

from lab7.replay import simulate
from lab7.workloads import Recipe, generate
from lab753 import recovery


def test_fixed_parity_and_failed_reserve_still_costs():
    tape = generate(Recipe("train", "slow_worker", 1, 123, 1800, True))
    passive = simulate(tape)
    run = recovery.serve(tape.recipe, passive, 2400, 2700, 1)
    assert run.finishes == simulate(tape, [(2400, 2700)]).finishes
    with pytest.raises(ValueError):
        recovery.serve(tape.recipe, passive, 2400, 2851, 2)
    unavailable = generate(replace(tape.recipe, reserve_available=False))
    passive = simulate(unavailable)
    result = recovery.compare(unavailable, passive, [], 2400, [(2250, "near")], 270)
    trial = result["arms"]["adaptive"]
    assert trial["unavailable"] == 1 and trial["start"] == 2400 and trial["cost_s"] == 900
    assert trial["delay_s"] == result["arms"]["passive"]["delay_s"]


def test_drain_release_never_anticipates_a_future_surge():
    tape = generate(Recipe("train", "rising_demand", 1, 123, 1800, True))
    run = simulate(tape)
    assert recovery.release(run, 1500, 1950) == 1590
    result = recovery.compare(tape, run, [], None, [(1400, "near")], 0)
    assert result["prep_cost_s"] == 30 and result["arms"]["adaptive"]["starts"] == 0
