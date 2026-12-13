import random

import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from logml.prevention_detector import (LEARNED, WorkerDetector, fit_models, load_models, observe,
                                       save_models, score, snapshots)
from logml.prevention_sim import Spec, make_tape, run_passive
from logml.v6_evidence import publish


def logs():
    return run_passive(make_tape(Spec("fixture", "burst", .085, "prolonged", 0, 327))).logs


def test_stale_delayed_and_duplicate_telemetry_and_prefix():
    data = logs()
    expected = observe(data, 900)
    assert observe(data[:30], 900) == expected
    delayed = [dict(e, run_id="other", event_id=str(i)) for i, e in enumerate(data[:30])]
    delayed.append(dict(delayed[-1], ingested_at=905, queue_depth=999))
    random.Random(7).shuffle(delayed)
    assert observe(delayed, 900) == expected
    assert observe(data[:27], 900)["features"] is None
    assert observe(data, 840)["data_status"] == "warmup"
    samples = [dict(e, completions=0, queue_depth=2, arrivals=0) for e in data[:30] if e["event_time"] != 810]
    features = observe(samples, 900)["features"]
    assert features["zero_completion_intervals"] == 2
    assert features["ratio_missing"] and features["retry_ratio"] is None


def test_batch_matches_incremental_and_verified_reload(tmp_path):
    data = logs()
    rows = snapshots(data)
    with pytest.raises(ValueError):
        fit_models([dict(r, label=1) for r in rows], [], 0)
    training = [dict(r, label=int(i % 2)) for i, r in enumerate(rows)]
    fitted = fit_models(training, [], 0)
    folder = tmp_path / "fit"
    publish(folder, {}, lambda stage: {"models": save_models(stage, fitted)})
    restored = load_models(folder)
    with threadpool_limits(limits=1):
        batch = score(rows, fitted)
        for method in LEARNED:
            detector = WorkerDetector(restored, method)
            for tick in (840, 900, 960, 1020):
                online = detector.observe(data, tick)["scores"]
                expected = batch[tick//60]["scores"]
                assert online["rule_eligible"] == expected["rule_eligible"]
                if tick >= 900:
                    assert np.isclose(online[method], expected[method], atol=1e-6)
            with pytest.raises(ValueError):
                detector.observe(data, 900)
    (folder / "models.pkl").write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        load_models(folder)
