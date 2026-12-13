from logml.worker_sim import CAPACITIES, FAMILIES, INTENSITIES, simulate_run, workload_specs
from logml.worker_truth import observe_stalls


def test_worker_is_reproducible_and_conserves_jobs():
    args = ("ramp", INTENSITIES[1], "interrupted", 41_000)
    run, logs, transitions = simulate_run(*args)
    assert (run, logs, transitions) == simulate_run(*args)
    assert sum(row["arrivals"] for row in logs) == sum(len(t.acknowledged) for t in transitions) + transitions[-1].pending
    completions = [job for t in transitions for job in t.acknowledged]
    assert completions == list(range(1, len(completions) + 1))
    truth = observe_stalls(transitions, start=0, end=run["observed_until"])
    assert any(episode["end_reason"] == "completion" for episode in truth["episodes"])
    assert not {"family", "seed", "onset", "capacity"} & logs[-1].keys()


def test_each_family_has_both_outcomes_and_seed_groups_are_disjoint():
    for family in FAMILIES:
        outcomes = []
        for capacity in CAPACITIES:
            run, _, transitions = simulate_run(family, INTENSITIES[1], capacity, 40_999)
            outcomes.append(bool(observe_stalls(transitions, start=0, end=run["observed_until"])["episodes"]))
        assert set(outcomes) == {False, True}
    assert len(simulate_run("burst", INTENSITIES[1], "normal", 40_999)[0]["arrival_changes"]) == 1
    assert len(simulate_run("double_burst", INTENSITIES[1], "normal", 40_999)[0]["arrival_changes"]) == 2
    seeds = {}
    specs = list(workload_specs())
    for spec in specs:
        assert seeds.setdefault(spec["seed"], spec["split"]) == spec["split"]
    assert len(specs) == 960
