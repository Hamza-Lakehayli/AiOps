import csv
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from logml_demo.scenario import DEFAULT_ARTIFACTS, DEFAULT_SCENARIO, iter_logs
from logml_demo.scoring import LiveScorer, RuleScorer


def test_minilm_auto_checks_cuda_availability_and_preserves_explicit_devices(monkeypatch):
    from logml.embeddings import MODEL_ID, REVISION, load_encoder

    cuda = SimpleNamespace(is_available=lambda: False)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda, set_num_threads=lambda _: None))
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(
        SentenceTransformer=lambda model, **options: (model, options)))
    assert load_encoder()[1]["device"] == "cpu"
    assert load_encoder(device="auto")[1]["device"] == "cpu"
    with pytest.raises(RuntimeError, match="cannot use a CUDA device"):
        load_encoder(device="cuda")
    cuda.is_available = lambda: True
    model, options = load_encoder(device="auto")
    assert model == MODEL_ID and options["revision"] == REVISION
    assert options["device"] == "cuda"
    assert load_encoder(device="cpu")[1]["device"] == "cpu"


def test_minilm_auto_retries_cpu_when_cuda_cannot_load(monkeypatch):
    from logml.embeddings import load_encoder

    def load(_model, *, device, **_options):
        if device == "cuda":
            raise RuntimeError("CUDA out of memory")
        return device

    torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: True), set_num_threads=lambda _: None)
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=load))
    assert load_encoder(device="auto") == "cpu"
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        load_encoder(device="cuda")


class StubEncoder:
    def encode(self, texts, **_kwargs):
        return np.asarray([[1.0, 0.0] * 192 for _ in texts], dtype=np.float32)


class StubModel:
    classes_ = np.array([0, 1])

    def predict_proba(self, features):
        probability = np.clip(features[:, 0] / 10.0, 0.0, 1.0)
        return np.column_stack((1.0 - probability, probability))


def _event(ts, *, event_id="bgl:1", message="worker ready", level="INFO"):
    return {
        "event_id": event_id,
        "ts": ts,
        "location": "R62-M0-NC-I:J18-U11",
        "level": level,
        "component": "APP",
        "message": message,
    }


def _stub_scorer(location="R62-M0-NC-I:J18-U11", **kwargs):
    return LiveScorer(
        StubEncoder(),
        StubModel(),
        StubModel(),
        {"rule": 2.0, "structured": 0.05, "hybrid": 0.05},
        location=location,
        **kwargs,
    )


def test_auto_replay_retries_failed_cuda_encoding_on_cpu(monkeypatch):
    import logml_demo.scoring as scoring

    class FailingEncoder:
        device = SimpleNamespace(type="cuda")

        def encode(self, texts, **_kwargs):
            raise RuntimeError("CUDA unavailable during encoding")

    devices = []

    def reload_encoder(*, device):
        devices.append(device)
        return StubEncoder()

    monkeypatch.setattr(scoring, "load_encoder", reload_encoder)
    scorer = _stub_scorer(embedding_device="auto")
    expected = _stub_scorer()
    scorer.encoder = FailingEncoder()
    scorer._message_cache["APP: cached"] = np.zeros(scoring.DIMENSIONS, dtype=np.float32)
    tick = 1_700_000_040
    for instance in (scorer, expected):
        instance.push_log(_event(tick - 30, message="cached"))
        instance.push_log(_event(tick - 20, event_id="bgl:2", message="new"))
    assert scorer.score_tick(tick) == expected.score_tick(tick)
    np.testing.assert_array_equal(scorer._message_cache["APP: cached"],
                                  expected._message_cache["APP: cached"])
    assert scorer.score_tick(tick + 60) == expected.score_tick(tick + 60)
    assert devices == ["cpu"]


def test_empty_window_returns_no_score_and_blank_text_uses_zero_embedding():
    scorer = _stub_scorer()
    tick = 1_700_000_040
    assert scorer.score_tick(tick) is None

    scorer.push_log(_event(tick + 1, message=""))
    result = scorer.score_tick(tick + 60)
    assert result is not None
    assert result["features"]["n_logs"] == 1
    assert result["scores"]["rule"] == 0
    assert result["above_threshold"] == {
        "rule": False,
        "structured": True,
        "hybrid": True,
    }
    assert len(scorer._message_cache) == 0


def test_window_uses_inclusive_lower_and_exclusive_tick_boundary():
    scorer = _stub_scorer()
    tick = 1_700_000_040
    scorer.push_log(_event(tick - 1800, event_id="bgl:1", level="WARNING"))
    scorer.push_log(_event(tick, event_id="bgl:2", level="FATAL"))

    result = scorer.score_tick(tick)
    assert result is not None
    assert result["features"]["n_logs"] == 1
    assert result["features"]["n_warning"] == 1
    assert result["features"]["n_fatal"] == 0


def test_lightweight_rule_matches_each_comparison_tick_without_loading_models(tmp_path, monkeypatch):
    import logml_demo.scoring as scoring

    def forbidden(*_args, **_kwargs):
        pytest.fail("Lightweight scoring must not load comparative artifacts")

    for name in ("load_encoder", "_load_verified_model", "load_frozen"):
        monkeypatch.setattr(scoring, name, forbidden)
    manifest = dict(status="trained", target="bgl_future_alert_episode", feature_names=scoring.FEATURE_NAMES,
                    validation_thresholds={"rule": {"threshold": 2.0}})
    (tmp_path / "frozen_model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    rule = RuleScorer.load(tmp_path)
    full = _stub_scorer()
    stamp = 1_700_000_040
    for offset in (-1800, -60, 0, 30):
        event = _event(stamp + offset, event_id=str(offset), level="WARNING")
        rule.push_log(event)
        full.push_log(event)
    for offset in (0, 60, 1800, 1860):
        lightweight = rule.score_tick(stamp + offset)
        comparative = full.score_tick(stamp + offset)
        if comparative is None:
            assert lightweight is None
            continue
        assert lightweight["features"] == comparative["features"]
        for field in ("scores", "thresholds", "above_threshold"):
            assert lightweight[field] == {"rule": comparative[field]["rule"]}


def test_learned_live_score_changes_when_recent_logs_expire():
    coefficients = [0.0] * 15
    coefficients[9] = 1.0  # Recent log count; unchanged 30-minute count.
    scorer = _stub_scorer(early_warning={
        "candidate": "recent",
        "models": {"recent": {"mean": [0.0] * 15, "scale": [1.0] * 15,
                             "coefficients": coefficients, "intercept": 0.0}},
        "policies": {"recent": {"threshold": 0.6}},
    })
    tick = 1_700_000_040
    scorer.push_log(_event(tick - 300, message=""))
    scorer.push_log(_event(tick, event_id="bgl:2", message=""))
    first = scorer.score_tick(tick)
    assert first["experimental_prediction"]["score"] == pytest.approx(0.73105858)
    assert first["experimental_prediction"]["above_threshold"] is True
    later = scorer.score_tick(tick + 360)
    assert later["features"]["n_logs"] == 2
    assert later["experimental_prediction"]["score"] == 0.5
    assert later["experimental_prediction"]["above_threshold"] is False
    assert scorer.score_tick(tick + 1860) is None


def test_message_cache_is_bounded_and_bad_inputs_are_rejected():
    scorer = _stub_scorer()
    tick = 1_700_000_040
    for index in range(3):
        message = ("unique alpha", "unique bravo", "unique charlie")[index]
        scorer.push_log(_event(tick - 30 + index, event_id=f"bgl:{index}", message=message))
    scorer.cache_limit = 2
    scorer.score_tick(tick)
    assert len(scorer._message_cache) <= 2

    with pytest.raises(ValueError, match="only event_id"):
        scorer.push_log({**_event(tick + 60), "category": "ALERT"})


def test_real_frozen_v1_scores_match_the_known_held_out_decision(monkeypatch):
    artifacts = Path(DEFAULT_ARTIFACTS)
    scenario_path = Path(DEFAULT_SCENARIO)
    required = [
        artifacts / "frozen_model_manifest.json",
        artifacts / "forest-structured.pkl",
        artifacts / "forest-hybrid.pkl",
        artifacts / "predictions.csv",
        artifacts / "bgl.sqlite",
        scenario_path,
    ]
    if not all(path.is_file() for path in required):
        pytest.skip("Run the V1 pipeline and scenario preparation to enable real-model parity")

    scenario = json.loads(scenario_path.read_text(encoding="utf-8"))
    expected = {}
    with (artifacts / "predictions.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if (
                row["location"] == scenario["location"]
                and row["timestamp_utc"] == scenario["comparison_utc"]
            ):
                expected[row["variant"]] = float(row["score"])
    assert set(expected) == {"rule", "structured", "hybrid"}

    scorer = LiveScorer.load(artifacts, location=scenario["location"])
    comparison = scenario["comparison_epoch"]
    original_open = Path.open

    def guarded_open(path, *args, **kwargs):
        if path.name == "predictions.csv":
            raise AssertionError("Live scoring must not open the offline predictions CSV")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", guarded_open)
    for event in iter_logs(artifacts, scenario_path):
        if event["ts"] >= comparison:
            break
        scorer.push_log({"ts": event["ts"], **event})
    result = scorer.score_tick(comparison)
    assert result is not None
    for variant, expected_score in expected.items():
        assert math.isclose(result["scores"][variant], expected_score, abs_tol=1e-5), (
            variant,
            result["scores"][variant],
            expected_score,
        )
