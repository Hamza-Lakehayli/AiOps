import pytest

from lab753 import evaluate, protocol
from lab75 import telemetry
from ops75.observations import Bin


def test_distinct_and_shared_loss_with_no_backfill():
    record = next(protocol.records(True))
    recipe = protocol.Load(**record["recipe"])
    raw = [Bin(t, (), 0, 0, 0, 0) for t in range(5, 2405, 5)]
    received, _ = telemetry.deliver(raw, recipe, True)
    merged, sources = evaluate.merge(raw, received, True, recipe.seed)
    assert set(sources) == {"local_only", "local", "blind", "transport"}
    for row, source in zip(merged, sources, strict=True):
        if 2160 < row.end <= 2205:
            assert source == "blind" and row == Bin(row.end)
        if 2100 < row.end <= 2280:
            assert row.calls is None


def test_pairing_rejects_different_reference_or_duplicate_copy():
    record = next(protocol.records())
    clean = dict(key=record["key"], profile="normal", split="progressive", stress=False,
                 episodes=[], recovery=dict(offered=20))
    with pytest.raises(ValueError):
        evaluate.check([record], [clean, clean])
    with pytest.raises(ValueError):
        evaluate.check([record], [clean, dict(clean, stress=True, episodes=[{}])])
