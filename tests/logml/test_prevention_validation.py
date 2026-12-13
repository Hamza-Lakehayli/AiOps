import pytest

from logml.prevention_selection import NOOP
from logml.prevention_validation import paired_gain, stress, verdict


def test_no_bootstrap_support_no_gain_and_telemetry_faults():
    pair = dict(pairs=[[0, 0]])
    assert paired_gain(pair, pair)["excluded"] == 1000
    rows = list(stress([dict(event_time=t, ingested_at=t) for t in range(0, 3000, 30)]))
    assert not any(1800 <= row["event_time"] < 1980 for row in rows)
    assert any(row["ingested_at"] > row["event_time"] for row in rows)
    assert len({row["event_time"] for row in rows}) < len(rows)


@pytest.mark.parametrize("failure", [dict(episodes=19), dict(non_useful_per_24h=1.1),
                                    dict(stale_notifications=1), dict(runs=119), dict(useful=0)])
def test_no_release_after_failed_shift(failure):
    policy = dict(selected=dict(method="rule"), qualified={"rule": {}})
    results = {k: {"rule": dict(episodes=20, useful=1, non_useful_per_24h=1, stale_notifications=0,
                               runs=120 if k.startswith("shift") else 288)}
               for k in ("test", "shift", "test_stress", "shift_stress")}
    assert verdict(policy, results)[0]["method"] == "rule"
    results["shift"]["rule"].update(failure)
    assert verdict(policy, results)[0] == NOOP
