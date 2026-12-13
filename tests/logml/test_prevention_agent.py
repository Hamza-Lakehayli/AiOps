from dataclasses import replace

import pytest

from logml.prevention_agent import Alert, Observation, PreventionAgent


def sample(tick=900, **kwargs):
    return replace(Observation("token", tick, tick-30, "ready", 4, 2, 1, 0, 110, 4), **kwargs)


def test_agent_is_causal_and_rejects_foreign_or_missing_data():
    alert = Alert("token", 900, 900, 1500, "hash")
    decide = lambda obs: PreventionAgent("token").propose(obs, alert, None)
    assert decide(sample()).disposition == "request_reserve"
    for obs in (sample(depth=0), sample(retries=0, balance=-1), sample(heartbeat=600), sample(instance="other"),
                sample(depth=float("nan")), sample(oldest=None)):
        assert decide(obs).disposition == "observe"
    with pytest.raises(TypeError):
        sample(onset=1500)


def test_single_escalation_and_early_release():
    agent = PreventionAgent("token")
    assert agent.propose(sample(1080), None, 930).disposition == "escalate_review"
    assert agent.propose(sample(1140), None, 930).disposition == "observe"
    for t in (1200, 1320):
        assert agent.propose(sample(t, depth=0, idle_intervals=0), None, 930).disposition == "observe"
    assert agent.propose(sample(1380, depth=0, idle_intervals=0), None, 930).disposition == "release_reserve"
