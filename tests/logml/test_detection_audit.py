from logml.detection_audit import attribution


def test_two_nearby_stalls_do_not_share_opportunity():
    truth = dict(observed_until=5400, episodes=[dict(onset=2103, end=2231), dict(onset=2231, end=2373)])
    result = attribution([1560, 1860, 2100, 2160], [1560, 1860, 2160, 5340], truth)
    assert (result["ready_tick"], result["opportunity"]) == (2, 1)
    assert result["counts"] == dict(useful=1, repeated=1, ongoing=1, censored=1)


def test_exact_bounds_missing_and_censoring():
    truth = dict(observed_until=3000, episodes=[dict(onset=1800, end=1920)])
    assert attribution([], [], truth)["opportunity"] == 0
    for tick in (1200, 1680):
        assert attribution([tick], [tick], truth)["counts"] == {"useful": 1}
    assert attribution([1740], [1740, 1800, 2280], truth)["counts"] == dict(late=1, ongoing=1, unmatched=1)
