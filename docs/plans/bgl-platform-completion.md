# Finish the BGL monitoring platform

Type: FEATURE · lakehouse, second log source, evaluation and reproducibility  
Executor: `run-atomic-plan` after explicit execution request. Progress: `docs/plans/bgl-platform-completion.progress.md`.

## Execution contract

Run every runnable task through its verification without asking for approval between phases. Record progress before long jobs and resume from verified logs, manifests and checkpoints. When a dependency is unavailable, try its fallbacks, record the exact blocker, and continue independent tasks. Tests using fixtures, a local filesystem, or controlled inference do not prove a real MinIO/Kafka/Qwen integration. Do not change published V1/V3 results, existing thresholds or the five-minute review cooldown. Do not initialize Git in the present non-Git workspace; if a repository exists at execution time, preserve user changes and use branch `plan/bgl-platform-completion`.

| ID | Requirement | Acceptance |
| --- | --- | --- |
| R1 | Add the Big Data path: Kafka → Spark → Delta Lake on MinIO, without breaking the current demo. | Live Kafka ingestion creates Delta Bronze, Silver, quarantine and Gold outputs on MinIO. Both dashboard modes keep using the current scorer while the analytics path is verified. |
| R2 | Verify parity, checkpoint recovery and scale before switching replay reads. | Compare the 35-log BGL run to SQLite and the existing scorer; restart a partially processed stream and reconcile outputs; run a larger workload and record measured resource and latency results. A verified Delta-backed replay runs without reading the SQLite events table. |
| R3 | Add a lightweight log-emitting application. | Reproducible healthy, benign spike and degradation scenarios publish actual Kafka events. Both dashboard modes can select the new source. Incident truth never enters model inputs. |
| R4 | Make warning timing interpretable and comparable by model. | Show anticipée (60–599 s), imminente (1–59 s) and tardive (at or after onset) separately, plus unique episodes and misses; test close onsets and delayed Qwen. |
| R5 | Improve Qwen evidence reliability and measure the effect. | Report exact rejection reasons; tighten citation handling without accepting invented evidence; evaluate baseline/candidate on paired keys and keep Qwen experimental. |
| R6 | Integrate local MLflow. | Existing BGL reports import into separate experiments without retraining or rerunning Qwen. Import is idempotent, and the demo runs with MLflow stopped. |
| R7 | Finish with one reproducible guide and consistent report. | Guide gives tested commands; report and diagrams separate measured results from pending hardware/infra tests and describe the current UI. |

R1–R3 and R6 follow earlier user decisions; R4, R5 and R7 are the improvements agreed in the progress review. OCR and automatic remediation are out of scope.

## Repository facts and fixed decisions

- `infra/compose.kafka-demo.yml` is the only Compose file. Kafka exposes `127.0.0.1:29092`; a containerized consumer cannot follow that advertised address. Add a second, internal listener advertised as `kafka:29094`, with its own listener name and security-protocol mapping. Keep the host and controller endpoints, existing cluster ID, storage volume and health check intact. Do not expose the internal listener on the host.
- `logml_demo/scenario.py::iter_logs` reads SQLite events only; `iter_references` independently reads BGL episodes. `logml_demo/replay.py::iter_envelopes` emits `log`, `tick`, `end` in order; `EnvelopeValidator` enforces a single location, contiguous sequence, minute ticks and strict ordering. Preserve that contract for demonstration sources. `LiveScorer.load`, `push_log` and `score_tick` already implement frozen inference; `logml/windows.py` and `logml/early_warning_data.py` define feature order and windows. `/api/runs` currently supports `{}` or `{"mode":"models"|"full"}`. The full mode queues the first strictly later tick for each new log and continues after Kafka finishes.
- Docker Desktop is installed but its Linux engine was unavailable during planning. Native Java was not found on PATH; use a Linux Spark container. Python on the host is 3.13; use Python **3.11** in the Spark image. Reference stack: Spark **3.5.6** with `org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.6`, Delta **3.3.2** via `io.delta:delta-spark_2.12:3.3.2`, and `hadoop-aws` matching the Hadoop version printed by that Spark runtime (record it before freezing; never guess). Check a pinned MinIO release on its registry and record the full image digest before committing. One Spark writer per table/run; no multi-cluster commit assumptions. Host memory is about 15.8 GiB. Start Spark with two local worker threads, two shuffle partitions, 2 GiB driver heap; do not run the CPU Qwen benchmark concurrently with the load test.
- **Analytics scope:** Bronze is a checkpointed stream. Silver and Gold can materialize a bounded batch for a completed run on command. Do not claim they have streaming refresh or move live scoring into Spark in this phase. The dashboard continues to score actual Kafka messages, including when replay input is read from Delta.
- **Data keys and separation:** Bronze key `(topic, partition, offset)` with original binary value, key, broker timestamp and ingestion time. Silver separates accepted log/tick/end records and quarantine with reason and provenance. Canonical logical key `(run_id, seq)`; identical duplicate messages keep the lowest `(partition, offset)`, conflicting messages quarantine that key and fail verification. Order by `seq` for replay, never by storage iteration. Process topics explicitly, not `subscribePattern` across the existing demo. For fixture/invalid records, retain them in Bronze. Never copy BGL labels, emitter reference journals, prompts or raw Qwen answers into the production inference stream.
- **Time and claims:** Keep benchmark scoring policies frozen. A positive 10-minute score does not provide an exact onset prediction. Use delivery time for the warning tag, especially for Qwen, and distinguish replay-clock lead from elapsed wall time. No alert or response is treated as a real outage or an action.
- References checked: [Spark/Kafka integration, 3.5.6](https://spark.apache.org/docs/3.5.6/structured-streaming-kafka-integration.html), [Delta compatibility](https://docs.delta.io/latest/releases.html), [Delta object storage](https://docs.delta.io/latest/delta-storage.html), [tracking server](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/).

## Tasks

### T0 — Record the baseline and restore local service access
- Covers R1, R7. Depends on none. Risk: high. Files: progress record.
- Verify frozen manifests, SQLite, 35-log scenario and benchmark report files; record hashes. Run `node --check logml_demo/static/demo.js` and `python -m pytest tests/logml tests/logml_demo -q`. Run `docker info`; if unavailable, start the installed Docker Desktop application once and wait for its readiness. Bring up only `bgl-demo` Kafka from its existing recipe, record the current volume and probe `127.0.0.1:29092`.
- Check: expected baseline is 73 passing tests with two opt-in skips, JS syntax green, and `python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092` succeeds when Docker is ready.
- Fallback: use the Docker Desktop diagnostics to identify engine/WSL or permission problems; if a restart would affect unrelated workloads, leave it and mark container-backed checks blocked. Continue T2 logic fixtures, T6–T10 whenever dependencies permit.
- Commit if applicable: `chore: record platform completion baseline`.

### T1 — Add the optional lakehouse runtime and internal Kafka listener
- Covers R1. Depends on T0 baseline record. Risk: high. Files: `infra/compose.kafka-demo.yml`, `infra/compose.lakehouse.yml`, `infra/Dockerfile.spark`.
- Start lake services with the same `bgl-demo` project and two `-f` arguments. Use named services `spark` and `minio`. Try MinIO tag `RELEASE.2025-04-22T22-12-26Z` on the documented official registry and pin its digest after verification. Pin Spark dependencies, set `s3a` endpoint to `http://minio:9000` with path-style addressing, and create bucket `bgl-lakehouse`. Use a named MinIO data volume and a named checkpoint volume; pass development credentials via environment, keep them out of logs and source control. Serve the local console only on loopback. Verify which Hadoop client ships in the runtime and match `hadoop-aws`; use a persistent dependency cache for repeat runs.
- Check: `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml -f infra/compose.lakehouse.yml config --quiet`; host broker probe; a Spark one-row Delta write and read on `s3a://bgl-lakehouse/smoke` from the Compose network; record runtime and storage evidence.
- Fallback: if the MinIO image mirror is unavailable, use the identical tagged release from its alternate official registry or build from that pinned upstream release. If online Maven resolution fails, use a verified pre-resolved dependency cache for the same coordinates. A local Delta directory permits development only, not R1 completion.
- Commit: `feat: provide isolated Spark and MinIO development runtime`.

### T2 — Persist Kafka envelopes in Delta Bronze with recovery
- Covers R1, R2. Depends on T1 for real verification. Risk: high. Files: `lakehouse/bronze.py`, `lakehouse/__init__.py`, `tests/lakehouse/test_bronze.py`.
- Provide a module CLI `python -m lakehouse.bronze --topic <run-topic> --output <delta-path> --checkpoint <path>` in the Spark runtime, using `kafka:29094` by default. Consume from earliest on fresh checkpoints, fail on data loss, and preserve Kafka metadata and bytes; never reuse a checkpoint for another topic/output. Support `--available-now` and `--max-offsets-per-trigger`. Add a recovery test that waits for a verified nonempty commit before stopping the app, appends a second group of records, restarts on the same checkpoint, and compares the distinct Kafka keys and contents with the input.
- Check: opted-in `python -m pytest tests/lakehouse/test_bronze.py -q` exercises real Kafka, Spark, Delta and MinIO; no missing or duplicated Kafka keys after restart. Local fixtures check schema and isolation.
- Fallback: simulate app interruption by terminating only a dedicated test driver after observing the first commit, instead of relying on a timing-dependent JVM interruption; rerun the same reconciliation.
- Commit: `feat: ingest recoverable Kafka Bronze records`.

### T3 — Materialize Silver and quarantine
- Covers R1. Depends on T2 Bronze schema. Risk: high. Files: `lakehouse/silver.py`, `tests/lakehouse/test_silver.py`.
- Add `python -m lakehouse.silver --run-id <id> --bronze <path> --silver <path> --quarantine <path>` for one explicitly selected, complete run/topic. Validate the current envelope fields and types (including control records), enforce the logical key rules above, and store a durable reason for each invalid or conflicting record. Check sequence, timestamp order, selected location and final tick against the scenario/manifest. Publish only verified completed snapshots; write each run under separate paths and a completion marker only after all tables succeed. Retrying the bounded materialization replaces only that run’s outputs.
- Check: `python -m pytest tests/lakehouse/test_silver.py -q` covers invalid JSON, label-like extra fields, invalid timestamps, exact duplicate, conflicting duplicate, same-time order and missing end. On a real clean replay, reconcile input rows by identity and verify 35 accepted log rows plus the original control rows.
- Fallback: use Spark SQL parsing for the main path and a bounded driver-side validation of the projected envelope/control fields if cross-record validation becomes impractical in SQL. Keep distributed normalization and prohibit collecting the full load-test payload for validation.
- Commit: `feat: validate Silver records and quarantine invalid input`.

### T4 — Compute Gold windows and prove score parity
- Covers R1, R2. Depends on T3. Risk: high. Files: `lakehouse/gold.py`, `lakehouse/parity.py`, `tests/lakehouse/test_parity.py`.
- Use existing tick records, `[tick−1800, tick)` per location, `[tick−300, tick)` for the six recent counts. Spark computes all nine V1 features, six V3 counts and run aggregates; keep the original UTC epoch and empty-window status. Recompute V1/V3 scores using the frozen Python scorer fed **freshly exported ordered Silver envelopes**; keep the verified feature parity and score parity as two checks. The scoring job must not load saved predictions as input; the oracle can score the same SQLite scenario independently. Keep scores and run manifest in separate Gold Delta tables. `python -m lakehouse.parity --scenario artifacts/demo/scenario.json --run-id <id>` assembles `artifacts/logml/lakehouse/parity.json`. Compare exact event identities, tick ordering and counts, floats within `1e-6`, thresholds and decisions; expect 35 logs and 773 numeric decisions with frozen artifacts. Record a mismatch by key with an actionable diagnostic.
- Check: `python -m pytest tests/lakehouse/test_parity.py -q`; real CLI reports zero differences including cutoff at exactly the tick and empty-message fractions. Confirm Gold can be read back from MinIO.
- Fallback: if the host’s frozen scorer dependencies are incompatible with the Spark Python, keep feature computation and Delta writes in the container; exchange a bounded, run-scoped JSONL of Silver envelopes and Gold scores with the existing host environment via a shared volume. This still requires the same parity checks.
- Commit: `feat: reconcile Gold analytics and frozen-model scores`.

### T5 — Verify a Delta-backed replay and a larger workload
- Covers R2. Depends on T4 for the Delta run; load testing may begin after T3. Risk: high. Files: `logml_demo/lakehouse_source.py`, `logml_demo/service.py`, `tests/logml_demo/test_lakehouse_source.py`.
- Provide a documented opt-in Delta-derived source using a versioned **export of a committed Silver Delta run**; export in Spark, include scenario and manifest with ordered event identities/hashes, and let the Python replay producer read that export. Name it Delta-derived, not direct Python S3 access. No reads of the SQLite `events` table in this mode; BGL reference episodes remain a separate file. Retain the existing SQLite demo and do not change defaults unless verification passes. Measure a deterministic load run of at least **100,000 logs** through Kafka/Bronze/Silver on a dedicated topic; record elapsed ingest/write time, logs/s, offset lag, P50/P95 arrival-to-commit when instrumented, RAM, disk, and exact config. Report Gold workload separately; do not extrapolate its throughput from Bronze.
- Check: same 35/35 logs and scoring parity when SQLite event reads are denied in a test; recovery artifact from T2; measurement report at `artifacts/logml/lakehouse/load.json`. Record what was and wasn’t measured.
- Fallback: if a single 100,000-log run hits resource limits, retry with bounded micro-batches on the same total input; if the machine still cannot finish, record the largest completed workload and exact shortfall. Keep Delta source opt-in.
- Commit: `feat: verify Delta-derived replay and lakehouse throughput`.

### T6 — Create the reproducible application log source
- Covers R3. Depends on T0 baseline; independent of Spark/MLflow. Risk: low. Files: `logml_demo/emitter.py`, `tests/logml_demo/test_emitter.py`.
- Create a small deterministic source around `iter_envelopes` and `publish_run`, with a manifest, fixed origin and integer seed. Provide `healthy`, `benign-spike`, `degradation-with-incident` and `degradation-without-incident` scenarios. Emit one location per run using the existing envelope fields. Include INFO/ERROR and realistic retries; do not insert target classes or “incident will start at” text. Store incident records only in a separate reference journal; tag source and reference as synthetic. Fixed scenario/seed/origin gives identical event IDs, relative times and content; `run_id` remains unique. Make enough precursor logs exist for a meaningful timing test without claiming predictive quality. Do not train on synthetic outputs yet.
- Check: `python -m pytest tests/logml_demo/test_emitter.py -q` verifies determinism, both outcomes for degradation, strict time ordering and no reference field in serialized Kafka envelopes.
- Commit: `feat: add deterministic application log scenarios`.

### T7 — Connect the new source to both replay modes
- Covers R3, R4 (source labeling). Depends on T6. Risk: high. Files: `logml_demo/api.py`, `logml_demo/service.py`, `tests/logml_demo/test_api.py`; UI is T8.
- Extend the start request with optional allowlisted `source` (`bgl` default or `synthetic`) and `scenario` (synthetic only; default `degradation-with-incident`). Keep existing clients valid. Route source preparation, log iterator and reference iterator in `RunService`; every source continues through the real Kafka producer. Add source/scenario and reference type to the snapshot. BGL models on synthetic logs are an explicit compatibility demonstration, not validated forecasts for the simulator. Group counts and timestamps per run; no mixing of ground truth between runs.
- Check: `python -m pytest tests/logml_demo/test_api.py -q`. Verify both sources, both modes, input rejection and label isolation. Start a real synthetic run with Qwen disabled/controlled; compare the accepted envelopes to the emitter output. Optional real Qwen check belongs to T9.
- Fallback: when alternate-source wiring conflicts with the existing scenario loader, convert the generated run to the same existing scenario manifest and use separate `logs_factory`/`references_factory` hooks; still exercise the same API and broker.
- Commit: `feat: route simulated application logs through Kafka`.

### T8 — Show source and timing outcomes without ambiguous episode credit
- Covers R3, R4. Depends on T7 for source controls; timing logic can run independently. Risk: high. Files: `logml_demo/warning_timing.py`, `logml_demo/static/demo.js`, `logml_demo/static/index.html`; add fixture coverage in `tests/logml_demo/test_warning_timing.py` as a separate verification change if needed.
- Add a source/scenario control next to existing mode buttons. Keep the BGL default and show synthetic labels in the interface. In the timing section, show warning counts by variant, unique episodes signaled and per-variant missed/unresolved counts. Use the earliest available matched warning to classify an episode; treat an episode with no match as unresolved until its reaction window closes and pending full-mode work has drained or been explicitly cancelled. A forecast matches the first strictly future onset within its original 10-minute horizon; if its decision tick is at exact onset, associate it with that onset. Only fall back to a reaction to a previous episode (within 10 minutes) once the forecast horizon is observed with no matching future onset. Before then show pending; if observation ends early show incomplete. Use Qwen publication time, never the input tick, for final lead; count each episode once per variant and once in the combined total. Do not announce an exact predicted shutdown; show the forecast interval and retrospectively confirmed tag. Record this policy as a separate operational protocol, without rewriting BGL benchmark reports.
- Check: `node --check logml_demo/static/demo.js`; `python -m pytest tests/logml_demo/test_warning_timing.py -q`. Test 599/60/59/1/0-second boundaries, delayed Qwen, duplicate warnings, two close onsets, and a censored end. Verify both starts, historical tags and phone-width layout in Chrome.
- Fallback: if browser tools are unavailable, use the installed Playwright runner with the same assertions. If transport is blocked, fixture the actual API snapshot and label that check separately from a real run.
- Commit: `feat: display per-model warning outcomes and source selection`.

### T9 — Diagnose Qwen rejections and validate a candidate
- Covers R5. Depends on T0 and existing sealed reports; does not require Spark or a GPU. Risk: high. Files: `logml/qwen_agents.py`, `logml/qwen_benchmark.py`, `tests/logml/test_qwen_agents.py`.
- Record a structured failure reason and stage (rank/decision and schema/unknown ID/repeated ID/not ranked/warn without evidence), without storing raw prompts or responses. Add an explicit revision with allowed IDs declared in role schemas: the ranker can reference only provided IDs; decision citations must come from ranked IDs. Keep deterministic validation, `abstain` and the existing live default. Unit-test equal inputs, duplicate and missing citations, empty ranking and exact outcome codes. Compare revisions on the same deterministic **validation-only** subset of up to 8 previously benchmarked keys, report both counts/denominators and p50/p95; use separate output and hashes. Keep the old frozen retrospective result and queue rules. A GPU rerun is optional evidence; never claim it ran when unavailable.
- Check: `python -m pytest tests/logml/test_qwen_agents.py tests/logml/test_qwen_benchmark.py -q`; real local CPU comparison records reasons and both variant results in a new report; no accepted invented citation. Use the existing smoke commands as readiness check, cap real comparison at 45 minutes, keep any partial runs.
- Fallback: if runtime-enumerated schemas fail, give the short allowed-ID list to each role explicitly and permit one bounded repair attempt on validation only; keep final validation. If Ollama remains unavailable, complete contract tests and mark real comparison blocked with the exact diagnostic.
- Commit: `feat: diagnose and compare Qwen citation validation`.

### T10 — Execute the existing MLflow plan
- Covers R6. Depends on T0 only. Risk: high. Files, checks and commits: [MLflow experiment tracking plan](mlflow-experiment-tracking.md).
- Execute that plan’s tasks in order; do not duplicate the baseline suite if already recorded. Publish V1, V3 and the frozen Qwen comparison. Include model/dataset provenance and the verified engine in future imports. Do not add tracking calls to the live dashboard or require MLflow for the other tasks.
- Check: run the existing plan’s repeated publication and restart tests and verify the demo with MLflow stopped.
- Fallback: apply the separate environment and server fallbacks from that plan. Keep the three reports available locally if publishing is blocked.

### T11 — Verify the integrated demo and update the project documents
- Covers R1–R7. Depends on recorded outcomes for T1–T10; blocked evidence never stops this task. Risk: low. Files: `docs/demo-kafka.md`, `docs/project-progress.md`, `docs/rapport-pfa.md`; regenerate the existing report’s Word copy only after checking its current Markdown/source and preserving the previous version if locked.
- Write one tested quick-start sequence covering Kafka/model-only, full Qwen, synthetic scenarios, optional lakehouse and optional MLflow. Update stale button names/test counts. Link evidence for parity, recovery, load and Qwen comparison; explicitly mark any unmeasured claims and preserved frozen results. Record full test output and actual environment. No unrelated infrastructure or changes to historical documents.
- Check: `node --check logml_demo/static/demo.js`; `$env:LOGML_DEMO_REAL_KAFKA='1'; python -m pytest tests/logml tests/logml_demo -q` with real Kafka; run the opt-in Spark/Delta tests and the documented bootstrap from a fresh isolated run. Verify Chrome can refresh both source modes and stop the full queue. Confirm the report can be reopened and does not describe Spark as deployed if only the filesystem fallback ran.
- Commit: `docs: verify the complete log monitoring workflow`.

## Final coverage

| Requirement | Evidence before marking complete |
| --- | --- |
| R1 | T1–T4: real Kafka → Delta on MinIO → table readback |
| R2 | T2, T4, T5: restart, parity and measured larger run; Delta-derived replay |
| R3 | T6–T8: reproducible emitter fixtures and real Kafka delivery |
| R4 | T7–T8: boundaries, close events and visible per-model totals |
| R5 | T9: rejection reasons and paired candidate comparison or explicit real-inference blocker |
| R6 | T10: idempotent publication, persistence and demo isolation |
| R7 | T11: tested startup guide, updated report, progress file with evidence and limits |

Do not report the entire platform complete if crucial real-service checks are blocked. Report which tasks passed, which proof was substituted, and which dependency or hardware is missing. Frozen model promotion, cloud services, authentication changes, alerts connected to real actions and discarding SQLite’s original datasets are outside this work.
