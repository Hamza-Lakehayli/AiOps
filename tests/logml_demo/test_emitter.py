from logml_demo.emitter import SCENARIOS, build_scenario
from logml_demo.replay import iter_envelopes
from logml_demo.scoring import RuleScorer


def test_scenarios_are_deterministic_and_labels_stay_outside_kafka():
    for name in SCENARIOS:
        manifest, logs, references = build_scenario(name)
        assert (manifest, logs, references) == build_scenario(name)
        stream = list(iter_envelopes(logs, manifest, "0" * 32))
        assert len([row for row in stream if row["kind"] == "log"]) == manifest["logs_total"]
        assert [row["ts"] for row in stream] == sorted(row["ts"] for row in stream)
        assert stream[-1]["kind"] == "end"
        assert not any("reference_type" in str(row) for row in stream)
        assert not any(name in log["event_id"] for log in logs)
        assert bool(references) == (name == "degradation-with-incident")


def test_paired_degradation_has_identical_observations_before_incident():
    _, adverse, references = build_scenario("degradation-with-incident", seed=42)
    _, benign, no_references = build_scenario("degradation-without-incident", seed=42)
    onset = references[0]["start"]
    assert not no_references
    assert [event for event in adverse if event["ts"] < onset] == [
        event for event in benign if event["ts"] < onset]
    assert sum(event["ts"] < onset for event in adverse) == 11
    scores = []
    for logs in (adverse, benign):
        scorer = RuleScorer({"rule": 2})
        for event in logs:
            if event["ts"] < onset:
                scorer.push_log(event)
        scores.append(scorer.score_tick(onset))
    assert scores[0] == scores[1]
