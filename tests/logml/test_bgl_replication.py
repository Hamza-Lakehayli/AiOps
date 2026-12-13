from logml.bgl_replication import compare, reserved
from logml.windows import included


def test_disjoint_location_band_and_all_episode_gain():
    locations = [str(i) for i in range(1000) if reserved(str(i))]
    assert locations and not any(included(loc, 5) for loc in locations)
    reports = compare([("a", 60, 300), ("b", 120, None)], [("a", 300), ("b", 900)],
                      {"rule": [0, 0], "trial": [1, 0]}, {"rule": 1, "trial": 1})
    assert reports["trial"]["recall_all"] == .5
    assert reports["trial"]["recall_covered"] == 1
    assert reports["trial"]["gain_vs_rule"]["contributing"] == 1
    assert reports["rule"]["gain_vs_rule"]["interval"] == [0., 0.]
