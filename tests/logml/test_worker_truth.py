from logml.worker_truth import Transition, observe_stalls


def test_stall_requires_120_seconds_of_pending_work_without_completion():
    before = observe_stalls([Transition(0, 1), Transition(119, 0, (1,))], start=0, end=150)
    assert not before["episodes"]
    exact = observe_stalls([Transition(0, 1), Transition(120, 0, (1,))], start=0, end=150)
    assert exact["episodes"] == [dict(onset=0, confirmed_at=120, end=120, end_reason="completion")]
    empty = observe_stalls([Transition(0, 0)], start=0, end=150)
    assert not empty["episodes"]


def test_continuous_stall_ends_only_with_observed_recovery_or_right_edge():
    steps = [Transition(0, 1), Transition(120, 3), Transition(245, 4), Transition(270, 2, (1,))]
    journal = observe_stalls(steps, start=0, end=300)
    assert len(journal["episodes"]) == 1
    assert journal["episodes"][0]["end"] == 270
    assert journal["unconfirmed_onset"] == 270
    journal = observe_stalls(steps[:-1], start=0, end=270)
    assert journal["episodes"][0]["end_reason"] == "observation_end"
    journal = observe_stalls([Transition(0, 0), Transition(270, 1)], start=0, end=270)
    assert journal["unconfirmed_onset"] == 270
