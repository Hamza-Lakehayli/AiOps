import pytest

from logml_demo.warning_timing import summarize


@pytest.mark.parametrize(("lead", "tag"), [
    (600, "unmatched"), (599, "advance"), (60, "advance"), (59, "imminent"),
    (1, "imminent"), (0, "late"), (-1, "late"), (-600, "late"), (-601, "unmatched"),
])
def test_delivery_boundaries(lead, tag):
    tick = 3000 - lead
    result = summarize([("rule", tick, tick)], [{"start": 3000}], 5000, True)
    assert result["counts"][tag] == 1
    assert result["detected"] == int(tag != "unmatched")


def test_qwen_credit_is_based_on_delivery_and_never_doubles_episode_count():
    warnings = [("qwen", 2700, 3900), ("v3", 2945, 2945), ("rule", 2940, 2940)]
    result = summarize(warnings, [{"start": 3000}], 4000, True)
    assert result["counts"]["advance"] == result["counts"]["imminent"] == result["counts"]["late"] == 1
    assert result["observed"] == result["detected"] == 1
    assert result["episodes"] == {"advance": 1, "imminent": 0, "late": 0}
    assert result["recent"][0]["lead_seconds"] == -900


def test_no_credit_until_revealed_and_no_false_alarm_for_truncated_observation():
    warning = [("hybrid", 2940, 2940)]
    for terminal, expected in ((False, "pending"), (True, "incomplete")):
        result = summarize(warning, [], 2980, terminal)
        assert result["recent"][0]["tag"] == expected
        assert result["recent"][0]["onset"] is None
    # One forecast must not claim both a prior and a following episode.
    result = summarize(warning, [{"start": 2910}, {"start": 3440}], 4000, True)
    assert result["detected"] == 1 and result["recent"][0]["onset"] == 3440
    pending = summarize(warning, [{"start": 2910}], 3000, False)
    assert pending["counts"]["pending"] == 1 and pending["detected"] == 0
    reacted = summarize(warning, [{"start": 2910}], 3600, True)
    assert reacted["counts"]["late"] == 1


def test_each_model_gets_its_own_unique_episode_counts():
    warnings = [("rule", 2950, 2950), ("rule", 2960, 2960), ("qwen", 2900, 3010)]
    result = summarize(warnings, [{"start": 3000}, {"start": 3400}], 5000, True,
                       ("rule", "qwen", "hybrid"))
    assert result["detected"] == 1
    assert result["by_variant"]["rule"]["detected"] == 1
    assert result["by_variant"]["rule"]["counts"]["imminent"] == 2
    assert result["by_variant"]["qwen"]["counts"]["late"] == 1
    assert result["by_variant"]["hybrid"]["missed"] == 2
