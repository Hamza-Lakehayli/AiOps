from logml.early_warning_metrics import WarningPolicy
from logml.warning_quality import choose_policy, last_severity


def test_gate_respects_strict_tick_and_recent_evidence():
    assert last_severity([100, 400], 400) == 100
    assert last_severity([100, 400], 2201) == -1
    rows = [("a", tick, tick + lead) for tick, lead in [(100, 59), (400, 60), (700, 599), (1000, 600)]]
    policy = WarningPolicy(rows, [2] * 4, [])
    result = policy.run(2, latest_severity=[99, 99, 400, 700])
    assert [row["outcome"] for row in result["trace"]] == ["late", "actionable", "unmatched"]
    assert policy.run(2, cooldown=600)["warnings"] == 2


def test_selection_will_not_trade_away_actionable_warnings():
    results = {"baseline": dict(actionable=2, non_actionable=100)}
    results.update({name: dict(actionable=1, non_actionable=4, within_budget=True)
                    for name in ("cooldown_10m", "cooldown_15m", "new_evidence")})
    assert choose_policy(results) == "baseline"
    results["cooldown_10m"].update(actionable=2, non_actionable=80)
    assert choose_policy(results) == "cooldown_10m"
