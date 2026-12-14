"""Bounded, single-run coordinator for the local Kafka replay demo."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any, Callable

from logml.evaluate import _utc
from logml.early_warning_data import MIN_LEAD
from logml.windows import HORIZON, LEVELS, WINDOW, next_tick

from .broker import DEFAULT_BOOTSTRAP, probe
from .replay import consume_run, create_run_topic, publish_run, replay_duration_seconds, topic_for_run
from .scenario import DEFAULT_ARTIFACTS, DEFAULT_SCENARIO, iter_logs, iter_references, load_scenario
from .scoring import LiveScorer, MODEL_NAMES, RuleScorer
from .emitter import SCENARIOS, DEFAULT_SCENARIO as DEFAULT_SYNTHETIC, build_scenario
from .lakehouse_source import load_export
from .warning_timing import summarize
from .continuous_scoring import ContinuousScorer
from .continuous import manifest,segment
from .checkpoint import Checkpoint


ACTIVE_STATES = {"starting", "warming_up", "running", "draining"}
TERMINAL_STATES = {"completed", "stopped", "failed"}
EVENT_LIMIT = 1000
LOG_LIMIT = 200
TIMELINE_LIMIT = 150
EVENT_PAGE_LIMIT = 200
COOLDOWN_SECONDS = 300
LOG_SEVERITY = {
    "INFO": "info",
    "WARNING": "warning",
    "SEVERE": "warning",
    "ERROR": "error",
    "FATAL": "critical",
    "FAILURE": "critical",
}


class ServiceError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_error(error: Exception) -> str:
    message = str(error).strip().replace("\r", " ").replace("\n", " ")
    return f"{type(error).__name__}: {message[:400]}"


@dataclass
class RunRecord:
    run_id: str
    topic: str
    scenario: dict[str, Any]
    state: str = "starting"
    mode: str = "models"
    source: str = "bgl"
    input_logs: list[dict[str, Any]] | None = None
    input_references: list[dict[str, Any]] | None = None
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    cursor_epoch: int | None = None
    logs_sent: int = 0
    logs_consumed: int = 0
    severity_counts: dict[str, int] = field(
        default_factory=lambda: dict.fromkeys(("info", "warning", "error", "critical", "unknown"), 0)
    )
    ticks_consumed: int = 0
    empty_window: bool = False
    prediction: dict[str, Any] | None = None
    decisions: int = 0
    stop_requested: bool = False
    error: str | None = None
    events: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=EVENT_LIMIT))
    logs: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=LOG_LIMIT))
    timeline: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=TIMELINE_LIMIT))
    severity_evidence: deque[tuple[int, str]] = field(default_factory=deque)
    rule_reviews: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=150))
    qwen_worker: Any = None
    references: dict[str, dict[str, Any]] = field(default_factory=dict)
    references_source: list[dict[str, Any]] = field(default_factory=list)
    warnings: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    last_warning: dict[str, int] = field(default_factory=dict)
    next_reference: int = 0
    next_event_seq: int = 0
    stop_event: threading.Event = field(default_factory=threading.Event)
    worker: threading.Thread | None = None
    publisher_result: dict[str, Any] | None = None
    consumer_result: dict[str, Any] | None = None
    progress: dict[str,Any] | None = None
    elapsed: float = 0
    segment_start: float | None = None

    @property
    def scored_variants(self):
        return ("rule",) if self.mode == "monitor" else MODEL_NAMES


class RunService:
    """Own the run lifecycle; only validated Kafka-consumed envelopes reach scoring."""

    def __init__(
        self,
        *,
        bootstrap: str = DEFAULT_BOOTSTRAP,
        artifacts: Path = DEFAULT_ARTIFACTS,
        scenario_path: Path = DEFAULT_SCENARIO,
        broker_probe: Callable[..., dict[str, Any]] = probe,
        scorer_loader: Callable[..., Any] | None = None,
        topic_creator: Callable[..., str] = create_run_topic,
        logs_factory: Callable[..., Any] = iter_logs,
        references_factory: Callable[..., Any] = iter_references,
        publisher: Callable[..., dict[str, Any]] = publish_run,
        consumer: Callable[..., dict[str, Any]] = consume_run,
        speed_multiplier: float | None = None,
        consumer_join_timeout: float = 45.0,
        qwen_loader: Callable[[], Any] | None = None,
    ) -> None:
        self.bootstrap = bootstrap
        self.artifacts = Path(artifacts)
        self.scenario_path = Path(scenario_path)
        self._delta_export = os.environ.get("LOGML_DEMO_DELTA_EXPORT")
        self._broker_probe = broker_probe
        self._scorer_loader = scorer_loader if scorer_loader is not None else partial(
            LiveScorer.load, embedding_device=os.environ.get("LOGML_DEMO_EMBEDDING_DEVICE", "auto"))
        self._topic_creator = topic_creator
        self._logs_factory = logs_factory
        self._references_factory = references_factory
        self._publisher = publisher
        self._consumer = consumer
        self.speed_multiplier = speed_multiplier
        self.consumer_join_timeout = consumer_join_timeout
        self._qwen_loader = qwen_loader
        self._qwen_allowed = os.environ.get("LOGML_DEMO_QWEN") != "0"
        self._qwen_slot = threading.Lock()
        self._lock = threading.RLock()
        self._active: RunRecord | None = None
        self._last: RunRecord | None = None
        self._broker_cache: tuple[float, dict[str, Any] | None, str | None] = (0.0, None, None)
        self._model_state = "not_loaded"
        self._model_error: str | None = None
        self.checkpoint = Checkpoint(self.artifacts)
        self._inventory = None

    def _broker_status(self, *, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            cached_at, cached, error = self._broker_cache
            if not force and now - cached_at < 5:
                return {
                    "ready": cached is not None,
                    "bootstrap": self.bootstrap,
                    "cluster_id": cached.get("cluster_id") if cached else None,
                    "error": error,
                }
        try:
            result = self._broker_probe(self.bootstrap, timeout=3.0)
            with self._lock:
                self._broker_cache = (time.monotonic(), result, None)
            return {
                "ready": True,
                "bootstrap": self.bootstrap,
                "cluster_id": result.get("cluster_id"),
                "error": None,
            }
        except Exception as exc:
            detail = _safe_error(exc)
            with self._lock:
                self._broker_cache = (time.monotonic(), None, detail)
            return {
                "ready": False,
                "bootstrap": self.bootstrap,
                "cluster_id": None,
                "error": detail,
            }

    def health(self) -> dict[str, Any]:
        broker = self._broker_status()
        try:
            scenario = load_scenario(self.scenario_path)
            scenario_ready = (
                (self.artifacts / "bgl.sqlite").is_file()
                and (self.artifacts / "episodes.test.jsonl").is_file()
            )
            scenario_status = {
                "ready": scenario_ready,
                "selection": scenario.get("selection"),
                "location": scenario.get("location"),
                "duration_seconds": replay_duration_seconds(scenario, self._replay_speed(scenario)),
                "compresses_gaps": "quiet_gap_cap_seconds" in scenario,
                "error": None if scenario_ready else "BGL SQLite or held-out episode file is missing",
            }
        except Exception as exc:
            scenario_status = {"ready": False, "error": _safe_error(exc)}
        try:
            RuleScorer.load(self.artifacts)
            rule_ready = True
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            rule_ready = False
        delta_ready = broker["ready"] and bool(
            self._delta_export and (Path(self._delta_export) / "manifest.json").is_file()
            and (self.artifacts / "episodes.test.jsonl").is_file())
        with self._lock:
            model = {
                "status": self._model_state,
                "error": self._model_error,
                "message": {
                    "not_loaded": "Le modèle sera chargé au lancement.",
                    "loading": "Chargement des modèles V1 et de MiniLM.",
                    "ready": "Modèles V1 gelés chargés.",
                    "unavailable": "Modèles V1 indisponibles.",
                }.get(self._model_state, self._model_state),
            }
        return {
            "broker": broker,
            "model": model,
            "scenario": scenario_status,
            "can_simulate": broker["ready"] and scenario_status["ready"],
            "can_simulate_synthetic": broker["ready"] and (self.artifacts / "frozen_model_manifest.json").is_file(),
            "can_simulate_delta": delta_ready,
            "can_monitor": rule_ready and broker["ready"] and scenario_status["ready"],
            "can_monitor_delta": rule_ready and delta_ready,
            "qwen_full_allowed": self._qwen_allowed,
        }

    def continuous_status(self):
        try:
            if self._inventory is None:
                self._inventory = manifest(self.artifacts)
            saved = self.checkpoint.load(self._inventory)
            return dict(self._inventory,ready=True,progress=saved["summary"] if saved else None)
        except (OSError,ValueError,KeyError,sqlite3.Error):
            return dict(ready=False,error="Période BGL absente ou point de reprise incompatible.")

    def rewind(self):
        with self._lock:
            if self._active and self._active.state in ACTIVE_STATES:
                raise ServiceError(409,"Rejeu actif.")
            self.checkpoint.reset()
            if self._last and self._last.source=="bgl-continuous":
                self._active = self._last = None
            self._inventory = None
            return dict(reset=True)

    def start(self, *, mode: str = "models", source: str = "bgl",
              scenario_name: str | None = None,rate: int = 200) -> dict[str, Any]:
        with self._lock:
            if mode not in ("models", "full", "monitor"):
                raise ServiceError(422, "Mode de rejeu inconnu.")
            if source not in ("bgl", "synthetic", "delta","bgl-continuous") or (
                scenario_name is not None and (source != "synthetic" or scenario_name not in SCENARIOS)
            ):
                raise ServiceError(422, "Source ou scénario inconnu.")
            if mode == "monitor" and source == "synthetic":
                raise ServiceError(422, "La surveillance BGL nécessite BGL ou son export Delta.")
            if self._active is not None and (
                self._active.state in ACTIVE_STATES
                or (self._active.qwen_worker is not None and self._active.qwen_worker.busy())
            ):
                raise ServiceError(409, "Une simulation est déjà en cours.")
            if mode == "full" and not self._qwen_allowed:
                raise ServiceError(503, "Le mode Qwen est désactivé sur ce serveur.")
            if mode == "monitor":
                try:
                    RuleScorer.load(self.artifacts)
                except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    raise ServiceError(503, f"Règle BGL indisponible: {_safe_error(exc)}") from exc
            logs = references = None
            saved = None
            if source=="bgl-continuous":
                if mode!="monitor" or type(rate)!=int or rate not in (50,200,500):
                    raise ServiceError(422,"Mode ou vitesse non pris en charge.")
                try:
                    self._inventory = manifest(self.artifacts)
                    saved = self.checkpoint.load(self._inventory)
                    previous = saved["cohort"] if saved else {}
                    if previous.get("finished"):
                        raise ServiceError(409,"Rejeu terminé. Recommencez explicitement.")
                    scenario = segment(self.artifacts,self._inventory,rate,previous.get("last_tick"),previous.get("last_key"))
                    scenario["resume"] = saved
                except (ValueError,OSError,KeyError,sqlite3.Error) as exc:
                    raise ServiceError(409,"Source ou point de reprise incompatible.") from exc
            elif source == "synthetic":
                scenario, logs, references = build_scenario(scenario_name or DEFAULT_SYNTHETIC)
            else:
                try:
                    scenario = load_scenario(self.scenario_path)
                    if source == "delta":
                        if not self._delta_export:
                            raise ValueError("Export Delta non configuré.")
                        exported, logs = load_export(self._delta_export)
                        if exported != scenario:
                            raise ValueError("L’export Delta ne correspond pas au scénario BGL.")
                except Exception as exc:
                    raise ServiceError(503, f"Scénario indisponible: {_safe_error(exc)}") from exc
                if not (
                    (source == "delta" or (self.artifacts / "bgl.sqlite").is_file())
                    and (self.artifacts / "episodes.test.jsonl").is_file()
                ):
                    raise ServiceError(503, "Les données BGL du scénario sont indisponibles.")
            broker = self._broker_status(force=True)
            if not broker["ready"]:
                raise ServiceError(503, f"Kafka indisponible: {broker['error']}")
            run_id = uuid.uuid4().hex
            run = RunRecord(
                run_id=saved["uid"] if saved else run_id,
                topic=topic_for_run(run_id),
                scenario=scenario,
                mode=mode,
                source=source,
                input_logs=logs,
                input_references=references,
            )
            if saved:
                run.elapsed = saved["elapsed"]
                run.progress = saved["summary"]
                run.logs_sent = run.logs_consumed = run.progress["logs"]
                run.cursor_epoch = run.progress["watermark"]
                run.decisions = run.progress["decisions"]
                run.ticks_consumed = run.progress["ticks"]
            if mode == "full":
                from .qwen_worker import QwenWorker

                run.qwen_worker = QwenWorker(run_id, scenario["location"], inference_slot=self._qwen_slot,
                                            load=self._qwen_loader)
            if self._last is not None and self._last.qwen_worker is not None:
                self._last.qwen_worker.close(cancel=True)
            self._last = self._active = run
            self._append(run, "status", {"state": run.state})
            worker = threading.Thread(
                target=self._run_worker,
                args=(run,),
                name=f"bgl-demo-run-{run_id[:8]}",
                daemon=True,
            )
            run.worker = worker
            worker.start()
            return self._snapshot(run)

    def stop(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            run = self._find(run_id)
            qwen_busy = run.qwen_worker is not None and run.qwen_worker.busy()
            if run.state not in ACTIVE_STATES and not qwen_busy:
                raise ServiceError(409, "Cette simulation n’est plus active.")
            if not run.stop_requested:
                run.stop_requested = True
                run.stop_event.set()
                if run.qwen_worker is not None:
                    run.qwen_worker.close(cancel=True)
                self._append(run, "stop_requested", {"cursor_epoch": run.cursor_epoch})
                run.updated_at = _now()
            return self._snapshot(run)

    def _find(self, run_id: str) -> RunRecord:
        if self._last is not None and self._last.run_id == run_id:
            return self._last
        raise ServiceError(404, "Simulation inconnue.")

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            return self._snapshot(self._find(run_id))

    def current(self) -> dict[str, Any]:
        with self._lock:
            return {"run": self._snapshot(self._last) if self._last is not None else None}

    def get_events(self, run_id: str, after: int = -1, limit: int = EVENT_PAGE_LIMIT) -> dict[str, Any]:
        if after < -1:
            raise ServiceError(422, "after must be -1 or a nonnegative sequence")
        limit = max(1, min(EVENT_PAGE_LIMIT, limit))
        with self._lock:
            run = self._find(run_id)
            events = list(run.events)
            oldest = events[0]["seq"] if events else run.next_event_seq
            latest = events[-1]["seq"] if events else run.next_event_seq - 1
            if events and after < oldest - 1:
                return {
                    "resync_required": True,
                    "events": [],
                    "oldest_seq": oldest,
                    "latest_seq": latest,
                }
            page = [event for event in events if event["seq"] > after][:limit]
            return {
                "resync_required": False,
                "events": page,
                "oldest_seq": oldest,
                "latest_seq": latest,
            }

    def benchmark(self) -> dict[str, Any]:
        path = self.artifacts / "report.json"
        if not path.is_file():
            raise ServiceError(503, "Le rapport V1 est indisponible.")
        report = json.loads(path.read_text(encoding="utf-8"))
        return {
            "target": report["target"],
            "target_semantics": report["target_semantics"],
            "test_period": report["test_period"],
            "test_windows": report["test_windows"],
            "episodes_total": report["episodes_total"],
            "episodes_eligible": report["episodes_eligible"],
            "variants": {
                name: {
                    "pr_auc_average_precision": values["pr_auc_average_precision"],
                    "matched_episodes": values["matched_episodes"],
                    "episodes_eligible": values["episodes_eligible"],
                    "episodes_total": values["episodes_total"],
                    "episode_recall_eligible": values["episode_recall_eligible"],
                    "episode_recall_all": values["episode_recall_all"],
                    "false_notifications_per_location_day": values[
                        "false_notifications_per_location_day"
                    ],
                    "median_lead_seconds": values["median_lead_seconds"],
                }
                for name, values in report["variants"].items()
            },
        }

    def shutdown(self, timeout: float = 5.0) -> None:
        """Interrupt and boundedly join an active run during API shutdown."""
        with self._lock:
            run = self._active
            if run is not None and run.qwen_worker is not None:
                run.qwen_worker.close(cancel=True)
            if run is None or run.state not in ACTIVE_STATES:
                return
            run.stop_requested = True
            run.stop_event.set()
            self._append(run, "stop_requested", {"reason": "server_shutdown"})
            worker = run.worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(0.0, timeout))

    def _append(self, run: RunRecord, kind: str, data: dict[str, Any]) -> None:
        with self._lock:
            run.events.append({"seq": run.next_event_seq, "type": kind, "data": data})
            run.next_event_seq += 1
            run.updated_at = _now()

    def _set_state(self, run: RunRecord, state: str) -> None:
        with self._lock:
            if run.state != state:
                if state in TERMINAL_STATES and run.qwen_worker is not None:
                    run.qwen_worker.close(cancel=state != "completed", cursor=run.cursor_epoch)
                run.state = state
                self._append(run, "status", {"state": state})

    def _snapshot(self, run: RunRecord) -> dict[str, Any]:
        shadow = run.qwen_worker.snapshot() if run.qwen_worker is not None else {"status": "disabled"}
        warnings = [(variant, tick, tick) for variant, ticks in run.warnings.items() for tick in ticks]
        warnings.extend(("qwen", tick, published) for tick, published in shadow.get("warning_times", ()))
        variants = list(run.scored_variants)
        if any("experimental_prediction" in result for result in run.timeline):
            variants.append("v3")
        if run.mode == "full":
            variants.append("qwen")
        return {
            "continuous":run.progress,
            "elapsed_seconds":run.elapsed+(time.monotonic()-run.segment_start if run.segment_start else 0),
            "lag":max(0,run.logs_sent-run.logs_consumed),
            "run_id": run.run_id,
            "topic": run.topic,
            "state": run.state,
            "mode": run.mode,
            "source": run.source,
            "scenario": run.scenario.get("selection"),
            "reference_type": "synthetic" if run.source == "synthetic" else "bgl",
            "created_at": run.created_at,
            "updated_at": run.updated_at,
            "cursor_epoch": run.cursor_epoch,
            "cursor_utc": _utc(run.cursor_epoch) if run.cursor_epoch is not None else None,
            "visible_start_epoch": run.scenario["visible_start_epoch"],
            "visible_end_epoch_exclusive": run.scenario["visible_end_epoch_exclusive"],
            "logs_sent": run.logs_sent,
            "logs_consumed": run.logs_consumed,
            "logs_total": run.scenario.get("logs_total"),
            "severity_counts": dict(run.severity_counts),
            "recent_logs": [
                {**log, "score_state": "unscored"}
                if run.state in TERMINAL_STATES and log["score_state"] == "pending" else log
                for log in run.logs
            ],
            "ticks_consumed": run.ticks_consumed,
            "decisions": run.decisions,
            "prediction": run.prediction,
            "simulated_reviews": len(run.warnings.get("rule", ())),
            "last_simulated_review": run.last_warning.get("rule"),
            "episodes_after_early_review": sum(ref["review_lead_seconds"] is not None
                                               for ref in run.references.values()),
            "stop_requested": run.stop_requested,
            "error": run.error,
            "references": list(run.references.values()),
            "timeline": list(run.timeline),
            "rule_reviews": list(run.rule_reviews),
            "qwen_shadow": shadow,
            "warning_timing": summarize(warnings, run.references.values(), run.cursor_epoch,
                                        run.state in TERMINAL_STATES and not shadow.get("busy"), variants),
        }

    def _load_scorer(self, run: RunRecord) -> Any:
        if run.source=="bgl-continuous":
            return ContinuousScorer.load(self.artifacts,run.scenario)
        if run.mode == "monitor":
            return RuleScorer.load(self.artifacts, location=run.scenario["location"])
        with self._lock:
            self._model_state = "loading"
            self._model_error = None
        try:
            scorer = self._scorer_loader(self.artifacts, location=run.scenario["location"])
        except Exception as exc:
            with self._lock:
                self._model_state = "unavailable"
                self._model_error = _safe_error(exc)
            raise
        with self._lock:
            self._model_state = "ready"
            self._model_error = None
        return scorer

    def _replay_speed(self, scenario: dict[str, Any]) -> float:
        if self.speed_multiplier is not None:
            return self.speed_multiplier
        return scenario.get("speed_multiplier", 60.0)

    def _run_worker(self, run: RunRecord) -> None:
        if run.source=="bgl-continuous":
            self._continuous_worker(run)
            return
        consumer_thread: threading.Thread | None = None
        try:
            scenario = run.scenario
            speed = self._replay_speed(scenario)
            duration = replay_duration_seconds(scenario, speed)
            # A compressed clip can publish many scoring ticks faster than the
            # CPU can evaluate them. Allow the consumer to drain that backlog.
            drain_timeout = max(self.consumer_join_timeout, 120) if "quiet_gap_cap_seconds" in scenario else self.consumer_join_timeout
            created_topic = self._topic_creator(self.bootstrap, run.run_id, timeout=15.0)
            if created_topic != run.topic:
                raise RuntimeError("Kafka topic creator returned a topic for another run.")
            scorer = self._load_scorer(run)
            references = (list(run.input_references) if run.input_references is not None else
                          list(self._references_factory(self.artifacts, self.scenario_path)))
            references.sort(key=lambda item: (item["start"], item["location"]))
            with self._lock:
                run.references_source = references  # observer-only; never passed to the producer
            self._set_state(run, "warming_up")

            consumer_results: dict[str, Any] = {}
            consumer_errors: list[Exception] = []

            def on_consumed(envelope: dict[str, Any]) -> None:
                self._on_consumed(run, scorer, envelope)

            def consume_worker() -> None:
                try:
                    consumer_results.update(
                        self._consumer(
                            self.bootstrap,
                            run.topic,
                            run.run_id,
                            scenario,
                            stop_event=run.stop_event,
                            on_envelope=on_consumed,
                            timeout=duration + max(30.0, drain_timeout),
                        )
                    )
                except Exception as exc:
                    consumer_errors.append(exc)
                    run.stop_event.set()

            consumer_thread = threading.Thread(
                target=consume_worker,
                name=f"bgl-demo-consumer-{run.run_id[:8]}",
                daemon=True,
            )
            consumer_thread.start()
            publisher_result = self._publisher(
                self.bootstrap,
                run.topic,
                run.run_id,
                run.input_logs if run.input_logs is not None else self._logs_factory(self.artifacts, self.scenario_path),
                scenario,
                stop_event=run.stop_event,
                on_ack=lambda envelope: self._on_ack(run, envelope),
                speed_multiplier=speed,
                timeout=20.0,
            )
            consumer_thread.join(timeout=drain_timeout)
            if consumer_thread.is_alive():
                run.stop_event.set()
                consumer_thread.join(timeout=2.0)
                raise TimeoutError("Le consommateur Kafka n’a pas terminé à temps.")
            if consumer_errors:
                raise consumer_errors[0]
            run.publisher_result = publisher_result
            run.consumer_result = consumer_results
            if run.stop_event.is_set() or publisher_result.get("stopped"):
                self._finish_references(run)
                self._set_state(run, "stopped")
                return
            if not publisher_result.get("completed") or not consumer_results.get("completed"):
                raise RuntimeError("Le producteur ou le consommateur n’a pas vu l’enveloppe end.")
            if publisher_result.get("acked_logs") != consumer_results.get("log_count"):
                raise RuntimeError("Le nombre de logs acquittés par Kafka diffère du nombre consommé.")
            with self._lock:
                run.logs_sent = int(publisher_result["acked_logs"])
                run.logs_consumed = int(consumer_results["log_count"])
            self._finish_references(run)
            self._set_state(run, "completed")
            self._append(run, "run_completed", {"logs_sent": run.logs_sent, "logs_consumed": run.logs_consumed})
        except Exception as exc:
            run.stop_event.set()
            with self._lock:
                run.error = _safe_error(exc)
                self._append(run, "error", {"message": run.error})
            self._finish_references(run)
            self._set_state(run, "failed")
        finally:
            if consumer_thread is not None and consumer_thread.is_alive():
                run.stop_event.set()
                consumer_thread.join(timeout=2.0)
            with self._lock:
                if self._active is run and run.state in TERMINAL_STATES:
                    self._active = run

    def _continuous_worker(self,run):
        scenario = run.scenario
        segment_id = run.topic.rsplit("-",1)[-1]
        errors,received = [],{}
        run.segment_start = time.monotonic()
        thread = None
        try:
            scorer = self._load_scorer(run)
            self.checkpoint.restore(scenario.pop("resume"),scorer)
            if self._topic_creator(self.bootstrap,segment_id,timeout=15)!=run.topic:
                raise ValueError("Unexpected topic")
            def commit():
                self.checkpoint.save(scenario,run.run_id,scorer,run.elapsed+time.monotonic()-run.segment_start)
                with self._lock:
                    run.progress = scorer.summary()
            def consume_one(envelope):
                self._on_consumed(run,scorer,envelope)
                if envelope["seq"]%4096==0:
                    commit()
                elif envelope["seq"]%100==0:
                    with self._lock:
                        run.progress = scorer.summary()
            def consume():
                try:
                    received.update(self._consumer(self.bootstrap,run.topic,segment_id,scenario,
                                    stop_event=run.stop_event,on_envelope=consume_one,timeout=120))
                except Exception as exc:
                    errors.append(exc)
                    run.stop_event.set()
            self._set_state(run,"running")
            thread = threading.Thread(target=consume,daemon=True)
            thread.start()
            sent = self._publisher(self.bootstrap,run.topic,segment_id,scenario["expected"](),scenario,
                                   stop_event=run.stop_event,on_ack=lambda e:self._on_ack(run,e),timeout=60)
            thread.join(125)
            if thread.is_alive() or errors:
                raise RuntimeError("Consumer interrupted")
            if not run.stop_event.is_set() and (not sent["completed"] or not received["completed"]
                    or sent["acked_logs"]!=received["log_count"] or scorer.cohort.total!=scenario["logs_total"]):
                raise ValueError("Incomplete BGL transport")
            commit()
            self._set_state(run,"completed" if scorer.cohort.finished else "stopped")
        except Exception as exc:
            run.stop_event.set()
            if thread and thread.is_alive():
                thread.join(5)
            run.error = _safe_error(exc)
            self._set_state(run,"failed")
        finally:
            run.elapsed += time.monotonic()-run.segment_start
            run.segment_start = None

    def _on_ack(self, run: RunRecord, envelope: dict[str, Any]) -> None:
        if envelope.get("kind") != "log":
            return
        with self._lock:
            run.logs_sent += 1
            if run.logs_sent % 25 == 0:
                self._append(run, "progress", {"logs_sent": run.logs_sent, "logs_consumed": run.logs_consumed})

    def _on_consumed(self, run: RunRecord, scorer: Any, envelope: dict[str, Any]) -> None:
        kind, timestamp = envelope["kind"], int(envelope["ts"])
        if run.source=="bgl-continuous":
            scorer.accept(envelope)
            with self._lock:
                run.cursor_epoch = timestamp
                run.ticks_consumed = scorer.cohort.ticks
                run.decisions = scorer.cohort.decisions
                if kind=="log":
                    event = envelope["event"]
                    severity = LOG_SEVERITY.get(event["level"].upper(),"unknown")
                    run.severity_counts[severity] += 1
                    run.logs_consumed = scorer.cohort.total
                    row = dict(event,timestamp=timestamp,severity=severity,score_state="unscored")
                    run.logs.append(row)
                    self._append(run,"log",row)
            return
        if kind == "log":
            event = {"ts": timestamp, **envelope["event"]}
            scorer.push_log(event)
            if run.qwen_worker is not None:
                run.qwen_worker.push(event)
            log_item = {
                "timestamp": timestamp,
                "location": event["location"],
                "level": event["level"],
                "severity": LOG_SEVERITY.get(event["level"].upper(), "unknown"),
                "component": event["component"],
                "message": event["message"],
            }
            with self._lock:
                run.logs_consumed += 1
                run.severity_counts[log_item["severity"]] += 1
                if event["level"] in LEVELS:
                    run.severity_evidence.append((timestamp, event["event_id"]))
                run.logs.append({
                    **log_item,
                    "event_id": event["event_id"],
                    "score_state": "warmup" if timestamp < run.scenario["visible_start_epoch"] else "pending",
                })
                self._append(run, "log", log_item)
            return
        if kind == "tick":
            visible = timestamp >= run.scenario["visible_start_epoch"]
            if run.qwen_worker is not None:
                run.qwen_worker.tick(timestamp, schedule=visible)
            with self._lock:
                run.ticks_consumed += 1
                run.cursor_epoch = timestamp
                while run.severity_evidence and run.severity_evidence[0][0] < timestamp - WINDOW:
                    run.severity_evidence.popleft()
            if not visible:
                self._append(run, "clock", {"cursor_epoch": timestamp})
                self._set_state(run, "warming_up")
                return
            self._set_state(run, "running")
            result = scorer.score_tick(timestamp)
            reference_due = (
                run.next_reference < len(run.references_source)
                and run.references_source[run.next_reference]["start"] <= timestamp
            )
            # The snapshot carries the clock during quiet periods. Avoid filling
            # the event buffer with repeated empty ticks during fast-forward.
            if result is not None or not run.empty_window or reference_due:
                self._append(run, "clock", {"cursor_epoch": timestamp})
            if reference_due:
                self._reveal_references(run, timestamp)
            with self._lock:
                self._record_log_decision(run, timestamp, result)
                if result is None:
                    run.prediction = {"timestamp": timestamp, "status": "insufficient_logs"}
                    if not run.empty_window:
                        self._append(run, "no_score", {"timestamp": timestamp, "reason": "empty_window"})
                    run.empty_window = True
                    return
                run.empty_window = False
                run.decisions += 1
                # Keep the latest view independent of the bounded event history.
                model = result.get("experimental_prediction")
                if model is None and "hybrid" in result["scores"]:
                    model = {
                        "model": "hybrid_v1", "score": result["scores"]["hybrid"],
                        "threshold": result["thresholds"]["hybrid"],
                        "above_threshold": result["above_threshold"]["hybrid"],
                    }
                run.prediction = {
                    "status": "scored", "timestamp": timestamp, "horizon_seconds": result["horizon_seconds"],
                    "rule_score": result["scores"]["rule"], "rule_threshold": result["thresholds"]["rule"],
                    "rule_above_threshold": result["above_threshold"]["rule"],
                    "model": model,
                }
                run.timeline.append(result)
                self._append(run, "score", result)
                self._record_warnings(run, result)
            return
        if kind == "end":
            with self._lock:
                run.cursor_epoch = timestamp
                if run.qwen_worker is not None:
                    run.qwen_worker.close(cancel=False, cursor=timestamp)
                self._append(run, "clock", {"cursor_epoch": timestamp})
            self._set_state(run, "draining")
            self._finish_references(run)
            return
        raise ValueError(f"Unexpected consumed envelope kind: {kind}")

    def _record_log_decision(
        self, run: RunRecord, timestamp: int, result: dict[str, Any] | None
    ) -> None:
        """Attach this decision to its logs under the run lock, replacing snapshot rows."""
        decision: dict[str, Any] = {"timestamp": timestamp}
        if result is not None:
            decision.update(scores=dict(result["scores"]), thresholds=dict(result["thresholds"]))
            if experimental := result.get("experimental_prediction"):
                decision["experimental_prediction"] = dict(experimental)

        # Kafka delivers logs in timestamp order. A tick at the same time as a
        # log comes first, so only the first strictly later minute can score it.
        for index in range(len(run.logs) - 1, -1, -1):
            log = run.logs[index]
            due = next_tick(log["timestamp"])
            if due < timestamp:
                break
            if due == timestamp and log["score_state"] == "pending":
                run.logs[index] = {
                    **log,
                    "score_state": "scored" if result is not None else "unscored",
                    "decision": decision,
                }

    def _reveal_references(self, run: RunRecord, cursor: int) -> None:
        source = run.references_source
        while run.next_reference < len(source):
            reference = source[run.next_reference]
            if reference["start"] > cursor:
                break
            run.next_reference += 1
            if not (
                reference["location"] == run.scenario["location"]
                and run.scenario["visible_start_epoch"]
                <= reference["start"]
                < run.scenario["visible_end_epoch_exclusive"]
            ):
                continue
            ref_id = f"{reference['location']}@{reference['start']}"
            early_review = next(
                (warning for warning in run.warnings["rule"]
                 if MIN_LEAD <= reference["start"] - warning < HORIZON),
                None,
            )
            outcomes: dict[str, str] = {}
            for variant in run.scored_variants:
                early = any(
                    reference["start"] - 600 < warning < reference["start"]
                    for warning in run.warnings[variant]
                )
                outcomes[variant] = "anticipated" if early else "pending"
            revealed = {
                "reference_id": ref_id,
                "location": reference["location"],
                "start": reference["start"],
                "end": reference["end"],
                "covered_30m": reference["covered_30m"],
                "outcomes": outcomes,
                "review_lead_seconds": reference["start"] - early_review if early_review is not None else None,
            }
            with self._lock:
                run.references[ref_id] = revealed
                self._append(run, "reference", revealed)

    def _record_warnings(self, run: RunRecord, result: dict[str, Any]) -> None:
        timestamp = int(result["timestamp"])
        forecast = result.get("experimental_prediction")
        if forecast and forecast["above_threshold"]:
            previous = run.last_warning.get("v3")
            if previous is None or timestamp - previous >= COOLDOWN_SECONDS:
                run.last_warning["v3"] = timestamp
                run.warnings["v3"].append(timestamp)
        for variant, value in result["scores"].items():
            score = float(value)
            threshold = float(result["thresholds"][variant])
            if score < threshold:
                continue
            last = run.last_warning.get(variant)
            if last is not None and timestamp - last < COOLDOWN_SECONDS:
                continue
            run.last_warning[variant] = timestamp
            run.warnings[variant].append(timestamp)
            warning = {
                "variant": variant,
                "timestamp": timestamp,
                "score": score,
                "threshold": threshold,
                "simulated_only": True,
            }
            if variant == "rule":
                warning["suggested_action"] = "review_location"
                warning["evidence_ids"] = sorted(event_id for ts, event_id in run.severity_evidence
                                                 if ts < timestamp)
                run.rule_reviews.append(warning)
            with self._lock:
                self._append(run, "simulated_warning", warning)
                for ref_id, reference in run.references.items():
                    outcome = reference["outcomes"][variant]
                    start = reference["start"]
                    if outcome == "pending" and start <= timestamp <= start + 600:
                        reference["outcomes"][variant] = "late"
                        self._append(
                            run,
                            "reference_outcome",
                            {
                                "reference_id": ref_id,
                                "variant": variant,
                                "outcome": "late",
                            },
                        )

    def _finish_references(self, run: RunRecord) -> None:
        cursor = run.cursor_epoch
        if cursor is None:
            return
        with self._lock:
            for ref_id, reference in run.references.items():
                for variant, outcome in tuple(reference["outcomes"].items()):
                    if outcome != "pending":
                        continue
                    final = "missed" if cursor >= reference["start"] + 600 else "undetermined"
                    reference["outcomes"][variant] = final
                    self._append(
                        run,
                        "reference_outcome",
                        {"reference_id": ref_id, "variant": variant, "outcome": final},
                    )
