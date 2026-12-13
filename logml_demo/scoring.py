"""In-memory live scoring with frozen V1 artifacts."""

from __future__ import annotations

import json
import logging
from collections import OrderedDict, deque
from pathlib import Path
from typing import Any

import numpy as np

from logml.embeddings import (
    DIMENSIONS,
    MODEL_ID,
    NORMALIZER,
    REVISION,
    encode_messages,
    load_encoder,
    normalize_message,
)
from logml.early_warning import MODEL_SIZES, load_frozen, score_logistic
from logml.early_warning_data import iter_feature_rows
from logml.evaluate import _load_verified_model
from logml.windows import FEATURE_NAMES, HORIZON, STEP, WINDOW, severity_rule_scores

logger = logging.getLogger(__name__)


MODEL_NAMES = ("rule", "structured", "hybrid")
LOG_EVENT_KEYS = {"event_id", "ts", "location", "level", "component", "message"}


class RuleScorer:
    """Score only the frozen BGL severity rule."""

    def __init__(self, thresholds, *, location=None):
        self.thresholds = {key: float(value) for key, value in thresholds.items()}
        self.location = location
        self._events: deque[tuple[int, str, str, str, str, str]] = deque()
        self._last_log_key: tuple[int, str] | None = None
        self._last_tick: int | None = None

    @staticmethod
    def _manifest(artifacts):
        manifest = json.loads((artifacts / "frozen_model_manifest.json").read_text(encoding="utf-8"))
        if manifest.get("status") != "trained":
            raise ValueError("Frozen V1 model manifest is not marked trained")
        if manifest.get("target") != "bgl_future_alert_episode":
            raise ValueError("Frozen V1 manifest has an unexpected target")
        if tuple(manifest.get("feature_names", ())) != tuple(FEATURE_NAMES):
            raise ValueError("Frozen V1 feature order does not match the live scorer")
        return manifest

    @classmethod
    def load(cls, artifacts: Path, *, location: str | None = None) -> "RuleScorer":
        manifest = cls._manifest(Path(artifacts))
        return cls({"rule": manifest["validation_thresholds"]["rule"]["threshold"]}, location=location)

    def push_log(self, event: dict[str, Any]) -> None:
        """Append one consumed Kafka log; the outer Kafka timestamp is attached by service."""
        if set(event) != LOG_EVENT_KEYS:
            raise ValueError("Live scorer accepts only event_id, ts, location, level, component, message")
        if isinstance(event["ts"], bool) or not isinstance(event["ts"], int):
            raise ValueError("Log timestamp must be an integer")
        if not all(isinstance(event[key], str) for key in LOG_EVENT_KEYS - {"ts"}):
            raise ValueError("Log fields must be strings")
        if self.location is not None and event["location"] != self.location:
            raise ValueError("Log is outside the selected scenario location")
        key = (event["ts"], event["event_id"])
        if self._last_log_key is not None and key <= self._last_log_key:
            raise ValueError("Live logs must be strictly ordered by timestamp and event_id")
        if self._last_tick is not None and event["ts"] < self._last_tick:
            raise ValueError("Live log arrived behind the replay clock")
        self._last_log_key = key
        self._events.append(
            (
                event["ts"],
                event["level"],
                event["component"],
                event["message"],
                event["event_id"],
                event["location"],
            )
        )

    def _window(self, timestamp):
        if isinstance(timestamp, bool) or not isinstance(timestamp, int) or timestamp % STEP:
            raise ValueError("Score timestamp must be an integer minute tick")
        if self._last_tick is not None and timestamp <= self._last_tick:
            raise ValueError("Score ticks must be strictly increasing")
        self._last_tick = timestamp
        cutoff = timestamp - WINDOW
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()
        window_events = [event for event in self._events if event[0] < timestamp]
        events = [(ts, level, component, message) for ts, level, component, message, _, _ in window_events]
        row = next(iter_feature_rows(events, [timestamp]), None) if events else None
        return (row[1], window_events) if row is not None else None

    def _result(self, timestamp, features, scores):
        return {
            "timestamp": timestamp,
            "features": {name: float(value) for name, value in
                         zip(FEATURE_NAMES, features[:len(FEATURE_NAMES)], strict=True)},
            "scores": scores,
            "thresholds": dict(self.thresholds),
            "above_threshold": {name: score >= self.thresholds[name] for name, score in scores.items()},
            "horizon_seconds": HORIZON,
        }

    def score_tick(self, timestamp):
        window = self._window(timestamp)
        if window is None:
            return None
        features, _ = window
        score = float(severity_rule_scores(np.asarray(features, dtype=np.float32)))
        return self._result(timestamp, features, {"rule": score})


class LiveScorer(RuleScorer):
    """Score rolling event windows with all frozen models."""

    def __init__(
        self,
        encoder: Any,
        structured_model: Any,
        hybrid_model: Any,
        thresholds: dict[str, float],
        *,
        location: str | None = None,
        cache_limit: int = 10_000,
        early_warning: dict[str, Any] | None = None,
        embedding_device: str = "cpu",
    ) -> None:
        if cache_limit < 1:
            raise ValueError("cache_limit must be positive")
        if set(thresholds) != set(MODEL_NAMES):
            raise ValueError("Frozen manifest must provide thresholds for all three variants")
        super().__init__(thresholds, location=location)
        self.encoder = encoder
        self.models = {"structured": structured_model, "hybrid": hybrid_model}
        self.cache_limit = cache_limit
        self.early_warning = early_warning
        self.embedding_device = embedding_device
        self._message_cache: OrderedDict[str, np.ndarray] = OrderedDict()

    @classmethod
    def load(cls, artifacts: Path, *, location: str | None = None,
             embedding_device: str = "cpu") -> "LiveScorer":
        artifacts = Path(artifacts)
        manifest = cls._manifest(artifacts)
        embedding = manifest.get("embedding", {})
        if (
            embedding.get("model") != MODEL_ID
            or embedding.get("revision") != REVISION
            or embedding.get("dimensions") != DIMENSIONS
            or embedding.get("normalizer") != NORMALIZER
        ):
            raise ValueError("Frozen V1 embedding manifest does not match the live scorer")
        thresholds = {name: manifest["validation_thresholds"][name]["threshold"] for name in MODEL_NAMES}
        # Single-row inference does not need a worker pool per tick.
        structured = _load_verified_model(artifacts, manifest, "structured").set_params(n_jobs=1)
        hybrid = _load_verified_model(artifacts, manifest, "hybrid").set_params(n_jobs=1)
        encoder = load_encoder(device=embedding_device)
        try:
            early_warning = load_frozen(artifacts)
        except FileNotFoundError:
            early_warning = None
        return cls(encoder, structured, hybrid, thresholds, location=location, early_warning=early_warning,
                   embedding_device=embedding_device)

    def _window_embeddings(
        self,
        events: list[tuple[int, str, str, str, str, str]],
    ) -> np.ndarray:
        occurrences: OrderedDict[str, int] = OrderedDict()
        for _, _, component, message, _, _ in events:
            text = normalize_message(component, message)
            if text:
                occurrences[text] = occurrences.get(text, 0) + 1
        total = np.zeros(DIMENSIONS, dtype=np.float64)
        occurrence_count = sum(occurrences.values())
        if occurrence_count == 0:
            return np.zeros(DIMENSIONS, dtype=np.float32)

        unique_texts = list(occurrences)
        for start in range(0, len(unique_texts), 32):
            batch_texts = unique_texts[start : start + 32]
            # Keep at most one encoder batch in temporary memory. The persistent
            # LRU stays bounded even if a single window contains > cache_limit
            # unique messages.
            batch_vectors = {
                text: self._message_cache[text]
                for text in batch_texts
                if text in self._message_cache
            }
            unseen = [text for text in batch_texts if text not in batch_vectors]
            if unseen:
                vectors = encode_messages(self.encoder, unseen, batch_size=32)
                for text, vector in zip(unseen, vectors, strict=True):
                    batch_vectors[text] = vector
                    self._message_cache[text] = vector
                    self._message_cache.move_to_end(text)
                    while len(self._message_cache) > self.cache_limit:
                        self._message_cache.popitem(last=False)
            for text in batch_texts:
                vector = batch_vectors[text]
                total += vector * occurrences[text]
                if text in self._message_cache:
                    self._message_cache.move_to_end(text)
        return (total / occurrence_count).astype(np.float32)

    @staticmethod
    def _positive_probability(model: Any, features: np.ndarray) -> float:
        classes = np.asarray(model.classes_)
        positive = np.flatnonzero(classes == 1)
        if len(positive) != 1:
            raise ValueError("Frozen classifier must contain exactly one positive class (1)")
        probabilities = np.asarray(model.predict_proba(features), dtype=np.float32)
        if probabilities.shape != (1, len(classes)) or not np.isfinite(probabilities).all():
            raise ValueError("Frozen classifier returned invalid probabilities")
        return float(probabilities[0, positive[0]])

    def score_tick(self, timestamp: int) -> dict[str, Any] | None:
        """Score one consumed minute tick; return None when the 30-minute window is empty."""
        window = self._window(timestamp)
        if window is None:
            return None
        features, window_events = window
        decision = features[:len(FEATURE_NAMES)]
        structured = np.asarray(decision, dtype=np.float32).reshape(1, len(FEATURE_NAMES))
        try:
            embedding = self._window_embeddings(window_events)
        except RuntimeError as exc:
            if self.embedding_device != "auto" or self.encoder.device.type != "cuda":
                raise
            logger.warning("MiniLM encoding failed on CUDA; switching this replay to CPU: %s", exc)
            self.encoder = load_encoder(device="cpu")
            self._message_cache.clear()
            embedding = self._window_embeddings(window_events)
        hybrid_features = np.concatenate(
            (structured, embedding.reshape(1, DIMENSIONS)),
            axis=1,
        )
        scores = {
            "rule": float(severity_rule_scores(structured)[0]),
            "structured": self._positive_probability(self.models["structured"], structured),
            "hybrid": self._positive_probability(self.models["hybrid"], hybrid_features),
        }
        result = self._result(timestamp, features, scores)
        if self.early_warning is not None:
            candidate = self.early_warning["candidate"]
            score = float(score_logistic(np.asarray(features[:MODEL_SIZES[candidate]]),
                                         self.early_warning["models"][candidate]))
            threshold = self.early_warning["policies"][candidate]["threshold"]
            result["experimental_prediction"] = {
                "model": candidate, "score": score, "threshold": threshold,
                "above_threshold": threshold is not None and score >= threshold,
            }
        return result
