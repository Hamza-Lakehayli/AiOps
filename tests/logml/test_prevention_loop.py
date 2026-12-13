from dataclasses import replace
import json

import pytest

from logml.prevention_loop import run_arm
from logml.prevention_policy import Authority
from logml.prevention_sim import WorkloadTape
from logml.v6_evidence import publish, sources


def scripted(tmp_path, monkeypatch, available):
    # Script the detector here only. There is no runtime path to this fixture.
    monkeypatch.setattr("logml.prevention_policy.verified_policy", lambda *_: dict(
        version="fixture", fit="test", eligible=True, policy=dict(method="rule", threshold=30, persistence=1)))
    monkeypatch.setattr("logml.prevention_policy.Notifications.emit", lambda self, row: row["tick"] == 960)
    auth = Authority("fit", "test")
    tape = WorkloadTape(tuple(range(850, 1340, 10)), bytes([48]*850+[5]*200+[0]*190+[48]*561), available)
    trials = {}
    for arm in ("passive", "shadow", "feedback"):
        trials[arm] = run_arm(tape, arm, auth, None, tmp_path / f"{arm}-{available}")
    return tape, trials


@pytest.mark.parametrize("available", [True, False])
def test_unchanged_prefix_and_reserve_cost(tmp_path, monkeypatch, available):
    tape, trials = scripted(tmp_path, monkeypatch, available)
    base, shadow, agent = trials.values()
    assert base.state.transitions == shadow.state.transitions
    assert base.state.transitions[:990] == agent.state.transitions[:990]
    assert base.state.truth()["episodes"]
    assert bool(agent.state.truth()["episodes"]) != available
    assert agent.events[-1]["reserve_seconds"] == 300
    assert list(agent.state.completions) == list(range(1, len(tape.arrivals)+1))
    if not available:
        assert base.state.transitions == agent.state.transitions


def test_cancel_and_spontaneous_recovery(tmp_path, monkeypatch):
    tape, _ = scripted(tmp_path, monkeypatch, True)
    auth = Authority("fit", "test")
    mild = replace(tape, service=bytes([48]*850+[5]*100+[48]*851))
    trial = run_arm(mild, "passive", auth, None, tmp_path / "mild")
    assert not trial.state.truth()["episodes"] and not trial.events[-1]["reserve_seconds"]
    ticks = iter(range(1500))
    with pytest.raises(InterruptedError):
        run_arm(tape, "feedback", auth, None, tmp_path / "stop", lambda: next(ticks) == 1011)
    events = [json.loads(line) for line in (tmp_path / "stop").read_text().splitlines()]
    assert events[-1]["event"] == "interrupted" and events[-1]["reserve_seconds"] == 21
    assert any(e["event"] == "released" for e in events)


def test_publish_scripted_traces_only_on_request(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    from logml.v6_evidence import digest

    def build(_):
        cases = {}
        for available in (True, False):
            _, trials = scripted(tmp_path, monkeypatch, available)
            cases["available" if available else "unavailable"] = {
                k: dict(frames=v.frames, events=v.events, truth=v.state.truth()) for k,v in trials.items()}
        return dict(scope="scripted_mechanics_only", cases=cases)

    target = Path("artifacts/v6/mechanics") if os.getenv("V6_RECORD_FIXTURES") == "1" else tmp_path / "recorded"
    report = publish(target, dict(fixture=digest(__file__), code=sources("prevention_loop", "prevention_policy",
                     "prevention_sim", "prevention_agent")), build)
    assert report["scope"] == "scripted_mechanics_only"
    assert report["cases"]["unavailable"]["feedback"]["truth"]["episodes"]
