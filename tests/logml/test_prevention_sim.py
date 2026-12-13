from collections import Counter

from logml.prevention_sim import Spec, WorkloadTape, make_tape, run_passive, specs
from logml.worker_sim import simulate_run


def test_seeds_disjoint_and_counts():
    runs = list(specs())
    trials = list(specs(True))
    assert Counter(s.split for s in runs) == dict(train=360, calibration=180, policy=216, test=288, shift=120)
    assert len({s.seed for s in runs + trials}) == len(runs) + len(trials)
    assert len(trials) == 480


def test_pilot_matches_old_transitions_and_fifo():
    for family in ("ramp", "constant", "burst", "double_burst"):
        spec = Spec("pilot", family, .085, "prolonged", 0, 41017)
        tape = make_tape(spec, v5_pilot=True)
        state = run_passive(tape)
        _, _, original = simulate_run(family, .085, "prolonged", 41017)
        assert state.transitions == original
        assert list(state.completions) == list(range(1, len(state.completions)+1))
        assert state.work == 160 * len(state.completions) + state.progress


def test_no_stall_without_arrival_and_exact_confirmation():
    assert not run_passive(WorkloadTape((), bytes(240), True)).truth()["episodes"]
    assert not run_passive(WorkloadTape((1,), bytes(121), True)).truth()["episodes"]
    assert run_passive(WorkloadTape((1,), bytes(122), True)).truth()["episodes"][0]["confirmed_at"] == 121
