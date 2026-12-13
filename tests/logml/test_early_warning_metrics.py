from logml.early_warning_metrics import evaluate_warnings, paired_recall_interval, select_threshold


def test_actionable_lead_and_cooldown_boundaries():
    rows = [("a", 0, 599), ("a", 299, 599), ("a", 300, 599),
            ("b", 0, 59), ("c", 0, 60), ("d", 0, 600)]
    episodes = [(loc, onset) for loc, _, onset in rows if loc != "a"] + [("a", 599), ("e", 90)]
    result = evaluate_warnings(rows, [1] * len(rows), 1, episodes)
    assert result["lead_times"] == [599, 60]
    assert result["episodes_covered"] == 2
    assert result["episodes_total"] == 5
    assert [item["outcome"] for item in result["trace"]] == [
        "actionable", "duplicate", "late", "actionable", "unmatched",
    ]


def test_late_warning_consumes_cooldown_and_disabled_stays_disabled():
    rows = [("a", 0, 59), ("a", 299, 600), ("a", 300, 600)]
    episodes = [("a", 59), ("a", 600)]
    found = evaluate_warnings(rows, [3, 3, 3], 3, episodes)
    assert [item["tick"] for item in found["trace"]] == [0, 300]
    policy = select_threshold(rows[:1], [3], episodes)
    assert policy["threshold"] is None
    assert evaluate_warnings(rows, [100, 100, 100], policy["threshold"], episodes)["warnings"] == 0


def test_bootstrap_pairs_locations():
    rows = [("a", 0, 60), ("b", 0, 60)]
    episodes = [("a", 60), ("b", 60)]
    raised = evaluate_warnings(rows, [1, 1], 1, episodes)
    disabled = evaluate_warnings(rows, [0, 0], None, episodes)
    assert paired_recall_interval(raised, disabled) == {
        "interval_95": [1.0, 1.0], "contributing_locations": 2, "exploratory": True,
    }
