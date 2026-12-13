from logml.worker_features import FEATURES, evaluation_label, iter_tick_inputs, score_inputs_at_tick


def sample(time, **changes):
    return dict(run_id="r", instance_id="worker", event_id=str(time),
                event_time=time, ingested_at=time, queue_depth=2, oldest_wait_s=12,
                arrivals=3, completions=1, retry_count=0) | changes


def test_batch_uses_only_received_causal_fields_and_matches_replay():
    logs = [sample(time) for time in range(0, 960, 30)]
    logs += [sample(900, arrivals=500), sample(-30, arrivals=500),
             sample(870, ingested_at=901, arrivals=500), sample(840, ingested_at=900, arrivals=500)]
    logs[29]["ingested_at"] = 901
    inputs = score_inputs_at_tick(logs, 900)
    assert tuple(inputs["features"]) == FEATURES
    assert inputs["features"]["arrivals_900"] == 29 * 3
    assert inputs["features"]["arrivals_60"] == 3
    assert list(iter_tick_inputs(logs, start=0, end=960)) == list(
        iter_tick_inputs(logs, start=0, end=960, replay=True))


def test_data_status_checks_warmup_heartbeat_and_coverage():
    all_logs = [sample(time) for time in range(0, 900, 30)]
    assert score_inputs_at_tick(all_logs, 899)["data_status"] == "warmup"
    assert score_inputs_at_tick(all_logs[:-3], 900)["data_status"] == "insufficient_data"
    assert score_inputs_at_tick(all_logs[6:], 900)["data_status"] == "ready"
    assert score_inputs_at_tick(all_logs[7:], 900)["features"] is None


def test_labels_use_onset_not_confirmation_and_exclude_active_or_censored_ticks():
    truth = dict(observed_from=0, observed_until=2400, episodes=[dict(onset=1500, end=1680)])
    assert evaluation_label(900, truth) == (1, "evaluable")
    assert evaluation_label(899, truth) == (0, "evaluable")
    assert evaluation_label(1560, truth) == (None, "active_episode")
    assert evaluation_label(1680, truth) == (0, "evaluable")
    assert evaluation_label(1681, truth) == (None, "censored")
