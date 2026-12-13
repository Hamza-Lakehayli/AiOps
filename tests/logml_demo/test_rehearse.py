from logml_demo.rehearse import summary


def test_drained_does_not_imply_valid_or_timely():
    run = dict(run_id="id", state="completed", decisions=2, logs_consumed=1, warning_timing=dict(recent=[]),
               qwen_shadow=dict(busy=False, counters=dict(scheduled=1, failed=1, lines_analyzed=1),
                                history=[dict(tick=60, seconds=3, status="invalid", late=True,
                                              stage="rank", rejection="schema", reason="private")]))
    report = summary(run, 5, 2, {60: 4}, 1, "cpu", None)
    assert report["drained"] and not report["valid"]
    assert report["rejection_counts"] == {"rank:schema": 1}
    assert "private" not in str(report)
