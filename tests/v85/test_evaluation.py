from lab85.demo import demo
from lab85.evaluate import summarize


def test_local_demo_reverses_learning_without_overwriting_cold_result():
    result = demo()
    assert result["initial_support"] == 0
    assert result["learned"]["advisory"] and not result["documented_warning"]
    assert result["before_feedback"]["cause"] is None
    assert result["after_feedback"]["cause"] == "dependency_latency"
    assert result["after_rollback"]["cause"] is None and not result["authority"]


def test_abstentions_false_advisories_and_ineligible_windows_are_distinct():
    def row(cause, prediction, **kwargs):
        r = dict(target=cause, scenario="subthreshold", prediction=prediction, ready=True, valid=True,
                 adaptive=60, cold=None, novelty=False)
        return dict(r, **kwargs)
    report = summarize([row("network_delay",None), row("network_delay","network_delay"),
                        row("network_delay", "dependency_latency"), row(None,None), row(None,None,valid=False)])
    assert report["feedback"]["precision"] == .5 and report["feedback"]["accuracy"] == 1/3
    assert report["feedback"]["abstained"] == 1 and report["coverage"] == .8
    assert report["adaptive"]["false_minutes"] == 1 and report["cold"]["hits"] == 0
