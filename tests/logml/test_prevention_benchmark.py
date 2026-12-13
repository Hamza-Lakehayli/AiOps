import pytest

from logml.prevention_benchmark import acceptable, decision
from logml.v6_evidence import publish, verify


def test_prevention_requires_early_gain_and_unharmed_service():
    row = dict(stalled_runs=20, early_avoided=dict(interval_95=[.01,.2]), pairs=dict(induced=0),
               stalled_s=300, completed=500, pending=0, restricted_p50_p95=[10,20], duty=.1)
    assert acceptable(row, row)
    for delta in (dict(pairs=dict(induced=1)), dict(early_avoided=dict(interval_95=[0,.2])),
                  dict(duty=.101), dict(restricted_p50_p95=[10,22]), dict(completed=499)):
        assert not acceptable(row, row | delta)
    assert decision({}, False) == "not_eligible"


def test_seal_refuses_modified_input_and_partial_evidence(tmp_path):
    folder = tmp_path / "trial"
    publish(folder, {"seed":1}, lambda _: {"n":480})
    with pytest.raises(ValueError):
        publish(folder, {"seed":2}, lambda _: {})
    (folder/"report.json").write_text("{}")
    with pytest.raises(ValueError):
        verify(folder)
