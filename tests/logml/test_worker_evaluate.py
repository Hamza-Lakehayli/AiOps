from logml.worker_evaluate import decisions, evaluate, paired_bootstrap, publication_verdict, select_policy


def row(tick, score):
    return dict(tick=tick, features={}, label=0,
                scores=dict(rule=score, rule_eligible=True, logistic=score, boosting=score))


def test_episode_denominators_and_repeat_credit():
    reference = dict(observed_from=0, observed_until=3600,
                     episodes=[dict(onset=time) for time in (1000, 2000, 2800)])
    group = [([row(420, 90), row(720, 90), row(1500, 0), row(2000, 90)], reference)]
    metrics = evaluate(group, "rule", 60)
    assert metrics["episodes"] == 3 and metrics["covered"] == 2 and metrics["anticipated"] == 1
    assert metrics["coverage"] == 2 / 3
    assert metrics["useful_recall_covered"] == 1 / 2
    assert metrics["useful_recall_all"] == 1 / 3
    assert metrics["counts"] == dict(useful=1, late=1, repeated=1, without_episode=0, censored=0)
    assert list(decisions([row(900, 90), row(960, 90), row(1200, 90)], "rule", 60)) == [
        "notify", "cooldown", "notify"]


def test_censoring_empty_bootstrap_and_observation_only():
    rows = [row(900, 90), row(1200, 90)]
    group = [(rows, dict(observed_from=0, observed_until=1800, episodes=[]))]
    metrics = evaluate(group, "logistic", 90)
    assert metrics["counts"]["censored"] == 1
    assert metrics["useful_recall_all"] is None
    assert select_policy(group)["candidate"] == "observe_only"
    assert paired_bootstrap(group, "logistic", 90, None)["excluded"] == 1000
    assert publication_verdict("observe_only", {"rule": metrics}, None) == "observe_only"
