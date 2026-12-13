import pytest
from logml.bgl_challenger import enrich, matrix, select
from logml.early_warning_metrics import WarningPolicy


def test_future_text_and_at_tick_levels_are_not_used():
    history = [(1000, "ERROR", "APP", "retry 1"), (1510, "FATAL", "APP", "retry 2"),
               (2090, "WARNING", "API", "new 3")]
    def features(events):
        return next(enrich(events, [(2100, [0]*15)]))
    assert features(history) == features(history + [(2100, "ERROR", "APP", "leak")])
    assert features(history)[-5:] == [1, 1, 10, 0, 2]


def test_test_access_and_validation_warning_budget():
    with pytest.raises(ValueError):
        matrix(None, "test")
    p = WarningPolicy([("a", 60, 300), ("a", 360, None)], [1, 1], [("a", 300)])
    assert select(p, 0)["threshold"] is None
    assert select(p, 1)["actionable"] == 1
