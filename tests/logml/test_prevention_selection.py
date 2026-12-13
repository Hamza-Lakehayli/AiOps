from logml.prevention_selection import METHODS, NOOP, Notifications, measure, select


def sample(t, value=1):
    return dict(tick=t, data_status="ready" if value is not None else "insufficient_data",
                scores=dict.fromkeys(METHODS, value) | {"rule_eligible": True})


def test_missing_breaks_persistence_ties_and_cooldown():
    n = Notifications(dict(method="logistic", threshold=1, persistence=2))
    assert [n.emit(sample(t, None if t==60 else 1)) for t in range(0, 540, 60)] == [
        False, False, False, True, False, False, False, False, True]


def test_ongoing_consumes_cooldown_and_unaffordable_is_disabled():
    group = [([sample(t) for t in range(900, 1860, 60)],
              dict(observed_from=0, observed_until=3000, episodes=[dict(onset=900, end=1100), dict(onset=1260, end=1400)]))]
    policy = dict(method="logistic", threshold=1, persistence=1)
    stats = measure(group, policy)
    assert stats["counts"]["ongoing"] == 1 and stats["useful"] == 0
    assert select(group)["selected"] == NOOP
