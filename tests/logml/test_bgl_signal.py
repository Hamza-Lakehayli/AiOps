import pytest

from logml.bgl_signal import available, classify, opportunities, split_profile


def test_signal_excludes_current_event_and_non_next_onsets():
    assert not available([3600], 3600, 1800)
    assert available([1800], 3600, 1800)
    assert classify(4200, set(), []) == "no_prior_event"
    assert classify(4200, {"opportunity", "suppressed"}, [3601]) == "cooldown"
    assert classify(4200, {"opportunity", "suppressed", "anticipated"}, [3601]) == "anticipated"
    first, second = opportunities([3600], [(4200, 4280), (4300, 4360)], [0, 6000])
    assert first[1800] and not second[1800]
    with pytest.raises(ValueError):
        split_profile(None, "test")
