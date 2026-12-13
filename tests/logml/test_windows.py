from logml.windows import assign_split, build_episodes, coverage, iter_decisions, joined_episode


def test_window_is_left_inclusive_right_exclusive():
    events = [(60, "WARNING", "APP", ""), (120, "ERROR", "APP", "logged")]
    assert list(iter_decisions(events, 60)) == [
        (120, [1, 1, 0, 0, 0, 0, 1, 1.0, 60]),
        (180, [1, 0, 0, 1, 0, 0, 1, 0.0, 60]),
    ]
    assert list(iter_decisions([])) == []


def test_future_horizon_and_episode_grouping():
    assert joined_episode(60, [59, 660]) is None
    assert joined_episode(60, [59, 60]) == 60
    assert list(build_episodes([0, 300, 601, 601])) == [(0, 300), (601, 601)]


def test_purge_and_coverage():
    bounds = {"train": (0, 2400), "test": (2400, 5000)}
    assert assign_split(1740, bounds) is None
    assert assign_split(1800, bounds) == "train"
    assert not coverage(4440, [4440], bounds, "test", 1800)
    assert coverage(4500, [3000], bounds, "test", 1800)
    assert not coverage(4500, [3000], bounds, "test", 300)
