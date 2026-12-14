# Phase 4 — Replace repetitive BGL playback with a continuous run

Type: FEATURE · [Parent and requirements](operator-readiness.md) · Executor: `run-plan` · Progress: `docs/plans/operator-readiness.progress.md` (untracked)

**Acceptance target:** the complete historical test period, not a handpicked list of alarms. At a default cap of 200 visible events/s, 482,331 events represent at least 40 minutes of playback, plus quiet periods and backpressure. A full endpoint-to-endpoint run is a verification task; a jury can inspect a portion and resume it later. The clock is explicitly accelerated. The 35-event regression clip remains available by name.

### T23: Define a full test-split source
- Implements: R13, R14. Depends on: T0. Risk: low.
- Files: `logml_demo/continuous.py`, `tests/readiness/test_bgl_source.py`, `docs/bgl-continuous.md`.
- Do: implement `manifest` and `iter_range` using `logml_demo/scenario.py::iter_logs` as a read-only field allowlist. Resolve the existing artifacts root on the server. Use `splits.json` test bounds, all locations, `(ts,event_id)` global order, lower inclusive / upper exclusive, no label join or prediction CSV. Stream bounded batches. Fingerprint the source and configuration, list UTC bounds, counts, distinct IDs and location count. Reject a missing database or mismatched checkpoint explicitly. Do not rewrite `scenario.json` or substitute Delta, which only contains the small reference export. Keep original timestamps and unfamiliar severity levels.
- Check: `python -m pytest -q tests/readiness/test_bgl_source.py` → boundaries, duplicate key rejection, tie ordering and missing-data state pass. `python -m logml_demo.continuous --inventory` → on the reviewed database 482,331 rows, 482,331 unique IDs, 67,153 locations, eight rows in the final partial minute.
- Commit: `Inventory and stream the entire chronological BGL test interval`.

### T24: Validate and pace a multi-location stream
- Implements: R13, R14. Depends on: T23. Risk: high.
- Files: `logml_demo/replay.py` (`iter_envelopes`, `publish_run`, `EnvelopeValidator`, `consume_run`), `logml_demo/continuous.py`, `tests/readiness/test_bgl_transport.py`.
- Do: opt in via a server-owned `continuous` manifest, never a client-supplied location wildcard. Keep single-location validation strict. Accept only known source locations in continuous mode, validate the exact ordered log ID digest against the source per chunk. Emit one shared minute tick **before** same-time events, preserve empty ticks, finish at the true exclusive end without fabricating a full final minute. Account for the final eight rows as ingested even when unscorable. Use a monotonic rate budget, default 200 logs/s, optional 50 or 500, no per-log fixed 0.75 s delay. Cap wall waiting on a historical idle gap at 2 s while feeding every intervening tick. Keep run isolation, sequence validation, bounded buffering, explicit stop and lag reporting. Slow the publisher when the consumer lags; no silent drops.
- Check: `python -m pytest -q tests/readiness/test_bgl_transport.py tests/logml_demo` → ordered same-second records, minute-boundary tie, last 6 s, duplicate, altered scope, cancellation, backpressure and existing clip tests pass. Real Kafka verification is mandatory in T28.
- Fallback: precompute a read-only batch index with minute offsets and digests in a separate derived directory. Stream consecutive batches into the same ordered validator with no rewriting of timestamps.
- Commit: `Pace multi-location replay without dropping historical ticks`.

### T25: Keep independent scoring state and evaluate only eligible labels
- Implements: R13, R14. Depends on: T24. Risk: high.
- Files: `logml_demo/continuous_scoring.py`, `logml_demo/service.py` (`_load_scorer`, `_on_consumed`, `_record_warnings`, `_reveal_references`), `tests/readiness/test_bgl_scoring.py`.
- Do: route continuous monitoring through a separate state owner, not a single `RuleScorer(location=None)`. Count and display all logs. For the existing 5% `logml.windows.included` cohort only, load the frozen severity threshold once, maintain one bounded rolling state per active location and key cooldowns and warnings by location. Expire empty windows, preserving outstanding cooldowns and pending label matches. Use `assign_split`, `iter_decisions` eligibility, 30-minute history, 60 s ticks and 600 s forecast horizon. Load cohort truth only on the observer side. Match useful warnings at 60–599 s lead to at most one episode and count duplicates. Report eligible windows, all vs covered recall, useful notifications, non-useful notifications per monitored location-day, lead distribution and unscored tail. Do not classify the other 95% of locations as negative examples. Report burst and non-burst intervals separately.
- Check: `python -m pytest -q tests/readiness/test_bgl_scoring.py tests/logml_demo` → interleaving two locations gives identical per-location results to independent replay, no cross-location matches or future labels. Test one inactive and one high-density window. Compare full counts in T28.
- Fallback: partition the active state by location hash into local bounded workers consuming synchronized ticks. Reconcile each partition before advancing the observer watermark. Keep reference rule output identical.
- Commit: `Separate whole-stream throughput from cohort-scoped prediction quality`.

### T26: Add durable continuation without double counting
- Implements: R13. Depends on: T25. Risk: high.
- Files: `logml_demo/checkpoint.py`, `logml_demo/service.py` (`RunRecord`, `RunService.start`, `_run_worker`, `stop`, `_snapshot`), `tests/readiness/test_bgl_resume.py`.
- Do: add source `bgl-continuous`, monitor mode only. Keep `bgl`, `delta`, `synthetic` and model comparisons unchanged. Persist the source fingerprint, logical run ID, last processed event/tick key, observer watermark, rolling state, cooldowns and cumulative counts in a local, transactional checkpoint outside tracked artifacts. Commit after validation and scoring, never on producer acknowledgment alone. Use a new transport topic per resumed segment, not a new logical run. Idempotently replay any uncommitted suffix after interruption. A manual stop means resumable pause. At EOF display « Rejeu terminé » until deliberate reset. Disallow reset while active. Rework duration, drain and timeout estimates for sustained streams. Retain bounded recent snapshots and a cumulative digest independent of the 1,000-event UI buffer.
- Check: `python -m pytest -q tests/readiness/test_bgl_resume.py tests/logml_demo` → pause during a shared timestamp, crash after publish before checkpoint, restart in a quiet period, changed source, cancellation and EOF. Resumed and uninterrupted executions must match IDs, decisions, warnings and totals exactly.
- Fallback: checkpoint only complete minute batches with idempotent output keys. Rebuild prior windows and cooldowns from a bounded source prefix before resuming; never count reconstruction as new playback.
- Commit: `Resume validated BGL runs from a committed event watermark`.

### T27: Make the long replay the normal monitoring experience
- Implements: R13, R17. Depends on: T26. Risk: low.
- Files: `logml_demo/api.py` (`start_run`), `logml_demo/static/index.html` (`log-source`), `logml_demo/static/demo.js` (health, start, refresh, stop).
- Do: use « BGL · période de test complète » by default for monitoring when provisioned. Label « Extrait de référence · 35 événements » separately. Expose « Démarrer », « Pause », « Reprendre », « Recommencer depuis le début » with explicit confirmation only for reset. Show source dates, current historical time, elapsed real time, unique processed/total, locations seen, scoring scope, throughput and lag. Label historical playback throughout. Preserve prior mode availability, event resync handling and `POST /api/runs` legacy callers. Accept only enumerated speeds and actions; no user paths. If source/broker unavailable say which prerequisite is missing.
- Check: `node --check logml_demo/static/demo.js` and `python -m pytest -q tests/logml_demo tests/readiness/test_bgl_resume.py` → syntax and API tests pass. `python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 18765` → browser shows readiness, selected scope and correct controls; reload does not restart playback.
- Commit: `Expose continuous replay progress, pause and explicit rewind`.

### T28: Reconcile the complete real replay
- Implements: R13, R14. Depends on: T27. Risk: high.
- Files: `lab_readiness/bgl_verify.py`, `tests/readiness/test_bgl_verify.py`, `docs/bgl-continuous.md`.
- Do: add a verifier that independently reads ordered source IDs, recomputes the expected digest, and checks final consumption, checkpoint, per-location decision parity, timestamps and observer totals. Use an isolated Kafka run as documented in `docs/demo-kafka.md`. Pause and resume in the burst; interrupt and restore the consumer once. Include peak memory, lag, throughput, completed duration and time to first decision. Retain successes and failures separately. Compare cohort decisions against `decisions.test.jsonl` offline only. Verify no replay rows enter `artifacts/live`, health training, real-time alert counts or intervention eligibility.
- Check: `python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092` → `KAFKA_ROUNDTRIP_OK`. `python -m lab_readiness.bgl_verify --full --interrupt` → exactly 482,331 visible events, 67,153 locations, no duplicate or missing IDs, 24,150 cohort events at 3,444 locations, 379,243 eligible decisions and 1,592 reference episodes on this checkout. Report any divergence before accepting. `python -m pytest -q tests/readiness/test_bgl_verify.py` → a dropped, repeated or reordered event fails verification.
- Fallback: with no Kafka, run `python -m lab_readiness.bgl_verify --full --direct` through the same envelope validator and scorer, recording **transport unverified**. With no local database, run isolated fixture tests and mark full replay blocked. Never claim either as Kafka acceptance.
- Commit: `Reconcile full-split BGL replay and publish honest coverage`.

## Exit

Historical ingestion and prediction quality have their own verdict. Neither counts as evidence of avoided crashes. Continue [live thesis verification](operator-readiness-5.md) even if the broker is unavailable.
