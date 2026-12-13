from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from logml.prevention_agent import Proposal
from logml.prevention_policy import Authority, Controller


@pytest.fixture
def authorization(monkeypatch):
    monkeypatch.setattr("logml.prevention_policy.verified_policy", lambda *_: dict(
        version="fixture", fit="test", eligible=True, policy=dict(method="rule", threshold=30, persistence=1)))
    return Authority("fit", "test")


def issue(controller, t):
    row = dict(tick=t, heartbeat=t-30, data_status="ready", scores=dict(rule=45, rule_eligible=True),
               features=dict(queue_depth=3, balance_300=1, retry_count_300=1, completions_60=0,
                             oldest_wait_s=45, zero_completion_intervals=2))
    return controller.observe(row), Proposal("request_reserve", "backlog_pressure", f"H{t-30}")


def test_authority_identity_duplicate_and_restart(authorization, tmp_path):
    path = tmp_path / "ledger"
    c = Controller(authorization, "token", path, arm="feedback")
    alert, proposal = issue(c, 900)
    assert c.authorize(900, proposal, replace(alert, instance="other")) == "invalid_alert"
    assert c.authorize(961, proposal, alert) == "invalid_alert"
    assert c.authorize(900, "Qwen", alert) == "invalid_proposal"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: c.authorize(900, proposal, alert), range(2))) == ["overlap", "scheduled"]
    assert c.advance(930, dict(event_time=900, ingested_at=900, run_id="token", queue_depth=1), True)
    assert not c.advance(991, dict(event_time=900, ingested_at=900, run_id="token", queue_depth=1), True)
    c.close(992, True)
    with pytest.raises(FileExistsError):
        Controller(authorization, "token", path)


def test_default_shadow_and_disabled_do_not_execute(authorization, tmp_path):
    for arm in ("shadow", "fixed"):
        authorization.enabled = arm == "shadow"
        c = Controller(authorization, "worker", tmp_path / arm, arm=arm)
        alert, request = issue(c, 900)
        assert c.authorize(900, request, alert) == "observation_only"
        assert not c.advance(930, None, True)
        c.close(930)


def test_lease_expiry_spacing_and_limit(authorization, tmp_path):
    c = Controller(authorization, "w", tmp_path / "l", arm="fixed")
    for t, expected in [(900, "scheduled"), (1200, "overlap"), (1500, "scheduled"), (2100, "limit")]:
        if t == 1200:
            alert, p = issue(c, t)
            assert c.authorize(t, p, alert) == expected
            assert not c.advance(1230, None, True)
            assert c.authorize(1230, p, alert) == "spacing"
            continue
        alert, p = issue(c, t)
        assert c.authorize(t, p, alert) == expected
        if expected == "scheduled":
            assert c.advance(t+30, dict(event_time=t, ingested_at=t, run_id="w", queue_depth=1), True)
            if t == 1500:
                assert not c.advance(t+330, None, True)
    c.close(2100)


def test_cancelled_start_cannot_be_replayed(authorization, tmp_path):
    c = Controller(authorization, "w", tmp_path / "reject", arm="fixed")
    alert, p = issue(c, 900)
    assert c.authorize(900, replace(p, reason="untrusted"), alert) == "unknown_reason"
    assert c.authorize(900, p, alert) == "scheduled"
    assert not c.advance(930, None, False)
    assert c.authorize(930, p, alert) == "duplicate"
    c.close(930, True)
    assert c.authorize(930, p, alert) == "cancelled"
