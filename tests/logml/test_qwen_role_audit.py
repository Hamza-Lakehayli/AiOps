import pytest
from logml.qwen_inputs import LogEvent, prepare_window
from logml.qwen_role_audit import direct, metrics


@pytest.mark.parametrize("ids, status", [(["L01"], "valid"), ([], "invalid"), (["L99"], "invalid"),
                                         (["L01", "L01"], "invalid")])
def test_direct_still_checks_evidence(ids, status):
    window = prepare_window("n", 1800, [LogEvent("a", 1790, "n", "INFO", "APP", "test")])
    answer = direct(window, lambda *_: dict(decision="warn", evidence=ids, reason="test"))
    assert answer["status"] == status
    assert "reason" not in answer


def test_late_and_skipped_do_not_get_timely_credit():
    samples = {("n", t): (None, dict(eligible=True, onset=t+70, rule=False)) for t in (60, 120)}
    data = {("n", 60): dict(result=dict(status="valid", decision="warn", seconds=20, roles={}))}
    result = metrics(list(samples), data, samples)
    assert result["counts"]["misses"] == 2 and result["counts"]["skipped"] == 1
