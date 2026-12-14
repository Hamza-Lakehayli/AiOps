# V9.2–V10 — Telemetry, operations and deployment plan

Type: FEATURE · Planned against `bc94f96` · [Product roadmap](../ROADMAP.md)

Executor: use `run-plan` for **V9.2 only**. Keep `docs/plans/v92-platform.progress.md` out of Git.
The later releases below are decision points, each requiring its own written plan before implementation.
These are product release numbers. The numbered V9.2–V9.5 steps in the [sealed V9 FIFO study](v9-adaptive-prevention.md) belong to that experiment; its protocol and results stay frozen.

## Goal and done-when

Connect an unfamiliar application without historical data, follow a request across services and explain a failure in the existing French console. Demonstrate the same decisions on identical fresh events delivered directly and through Kafka. Show exactly which events were delayed, rejected or lost. An installation with no broker, tracker, model key or training data must still work.

**First delivery:** basic GitHub Actions CI, then a direct vertical slice with OpenTelemetry Collector and Prometheus. **Second delivery:** optional Kafka, durable forwarding, replay and failure testing. Promote neither a new dependency nor a transport on the strength of a demo alone.

## Context and boundaries

| Current path | Decision |
|---|---|
| `ops86/server.py::create_app` → `ingest` / `otlp`; `ops86/monitor.py::Monitor.sample_app` handles probes and inboxes | Route both through a single ingestion boundary before `Monitor.ingest`. Keep current paths, responses, application scope and version checks. |
| `ops86/forward.py::forward`, `ops86/agent.py::Inbox`, `ops87/otel.py::normalize` | Reuse the documented event format and OTLP JSON subset. Preserve source time, unique IDs, trace linkage, units, exclusions and the difference between a probe and customer traffic. |
| `ops84/stream.py::Monitor.ingest`, `ops85/stream.py::Learner.ingest`, `ops88/agents.py::coordinate`, `ops86/operations.py::prioritize` | Keep one live decision owner per application. Learning and advisor output remain advisory. No replay into active detection, approvals or training. |
| `ops7/stream.py::relay`, `project`, `consume`; `infra/compose.ops7.yml` | Reuse the outbox and receipt pattern, with a separate generic namespace, broker fixture and credentials. Never repurpose the shop topics. |
| `logml/tracking.py::publish`, `lab7/evidence.py::publish` / `verify`, `lab9/study.py` | Extend aggregate experiment reporting without replacing seals, retraining on test data or coupling detection to MLflow. |

## Technology decisions

| Priority | Choice | Adoption criterion |
|---|---|---|
| Keep | Python 3.13, FastAPI, Pydantic, pytest, NumPy, scikit-learn, SQLite, Docker Compose | Reuse current application and test conventions. Keep one root `requirements.txt`, Windows CMD instructions and a lightweight local startup. Pin optional infrastructure images separately. |
| Start now | GitHub Actions | Exercise the portable test subset on Windows and Linux on pull requests. Keep customer data, real model credentials and deployment permissions out of CI. |
| V9.2 | OpenTelemetry Collector, Prometheus, optional Kafka | Add scoped logs, traces and metric collection; expose AiOps health metrics. Demonstrate recovery and throughput benefit before recommending the broker. |
| V9.3 | PostgreSQL; evaluate Loki for logs and **one of** Tempo or Jaeger for traces | Move shared operational metadata only after isolation, migration and restore tests. Compare cost, retention, deletion and query latency against the local baseline. Grafana links are optional; AiOps remains the decision console. |
| V9.4 | Extend MLflow; evaluate Prefect, Pandera and pandas for offline jobs | Start with existing sealed reports. Introduce scheduled retries and batch validation where repeatable jobs or dataset errors justify them. Keep Pydantic and contract checks on the live path. Reuse Spark, Delta Lake and MinIO for large historical studies. |
| Conditional | DVC and Feast | Evaluate DVC only for approved large dataset sharing beyond local seals. Evaluate Feast only if multiple training and serving pipelines demonstrably disagree on shared features. Neither is a startup dependency. |
| V9.5–V10 | Evaluate LangGraph, kind, Kubernetes and Terraform | Require evidence that orchestration improves the existing coordinator. Require safe shared state and a real deployment need before replicas or provisioning automation. |

### Target data flow

```text
Logs / gauges / spans / approved business and change events
    → local adapters or Collector → validate scope, normalize, mask
        ├─ direct (default) → live decision owner → incident evidence → console
        └─ durable outbox → Kafka → live decision owner → same console
                                  └→ independent archive → isolated replay / evaluation
Prometheus → bounded metric adapter → same validation boundary
AiOps /metrics → Prometheus (platform health, excluded from application inputs)
Reviewed snapshots → offline validation → evaluation → MLflow → independent review
```

No user-supplied network targets, wide discovery scans, raw payloads on the broker, private labels in metrics, cross-application joins, or unrestricted agent tools. Preserve the [impact privacy boundary](v911-impact.md), read-only operations, explicit healthy-window review and separate lab approvals. The [V9 decision](../v9-prevention.md) remains `review_only`.

## Requirements

| ID | Requirement | Acceptance check | Source |
|---|---|---|---|
| R1 | Start CI before feature delivery. | T1 runs the local suite without secrets or external services. | User: prioritize CI |
| R2 | One contract and dashboard for direct and streaming modes. | T2 and T7 compare accepted, rejected and deduplicated observations and incident decisions. | User: optional Kafka |
| R3 | Collect internal telemetry and expose platform health. | T3–T5 correlate real test calls, verify units and show missing instrumentation. | User: Collector, Prometheus and discovery |
| R4 | Buffer and replay with isolated consumers. | T6–T9 reconcile acknowledged IDs through outages and prove replay cannot change live state. | Derived: current 30 s freshness limit |
| R5 | Measure cost, throughput, delay and loss before promotion. | T10 publishes paired results, failures and resource use. | User: streaming validation |
| R6 | Preserve the local product and stage later infrastructure. | T11 records the release decision and links the next plan to the adoption criteria below. | User: technology roadmap |

## Tasks

Commands run from the repository root. New test paths are deliverables of the named task. A skipped external check is **blocked**, not passed. Use disposable resources only. Each commit below belongs to future execution.

### T0 — Establish a clean baseline
- Implements: R1–R6 (enabler). Depends on: none. Risk: low.
- Files: local progress file only. Check `git status --porcelain` is empty, run `git switch -c plan/v92-platform` from updated `main`, record `git rev-parse HEAD` and the test outcome. Keep the progress file in `.git/info/exclude`. Never reset a dirty branch.
- Check: `python -m pytest -q tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py` → record passes and failures before edits. `git diff --exit-code` → clean.
- Commit: `git commit --allow-empty -m "V9.2: Record platform baseline"` on the plan branch.

### T1 — Introduce lightweight CI
- Implements: R1. Depends on: T0. Risk: high.
- Files: `.github/workflows/ci.yml`, `docs/ci.md`.
- Do: use read-only repository access, Python 3.13, Windows/Linux jobs and the root dependencies. Check `live.js` and `operator.js` syntax and run the T0 suite. Keep Docker, hosted inference, release secrets and private study artifacts outside the default jobs. Pin external actions by reviewed commit.
- Check: `node --check ops86/static/live.js` and `node --check ops86/static/operator.js` → exit 0; T0 suite → no new failures. Require both hosted jobs green before merge.
- Fallback: if a runner cannot install the research stack, install exact matching console/test pins selected from the root file in the workflow. Document the full-suite job separately. Never weaken assertions to make CI green.
- Commit: `V9.2: Check console contracts on Windows and Linux`.

### T2 — V9.2.1: Normalize the ingress contract
- Implements: R2. Depends on: T0. Risk: high.
- Files: `ops92/envelope.py`, `ops86/monitor.py`, `tests/v92/test_contract.py`.
- Do: introduce `prepare(policy, record, span, lock_wait, received_at)` at the common `Monitor.ingest` boundary. Return schema version, namespace, contract digest, service/release, signal kind, stable source ID, event and receipt times, validated measurements, exclusions, masked template or documented code, and scoped trace aliases. Preserve the same timestamp and ID on retry. Reject unknown kinds and conflicting IDs; keep business/change events opt-in and outside live detection until mapped. Never persist a raw message.
- Check: `python -m pytest -q tests/v92/test_contract.py tests/v87/test_discovery.py tests/v86/test_live.py` → exact direct-mode decisions and citations, no raw secrets, wrong-scope and invalid-unit cases rejected.
- Fallback: run `prepare` in comparison mode beside the old path until normalized records preserve all documented signature and trace outcomes; block streaming enablement on any mismatch.
- Commit: `V9.2.1: Define scoped masked telemetry envelopes`.

### T3 — V9.2.2: Connect a standard collector
- Implements: R3. Depends on: T2. Risk: high.
- Files: `infra/compose.v92.yml`, `infra/otel.v92.yaml`, `tests/v92/test_collector.py`.
- Do: add an isolated Collector profile. Export supported HTTP JSON batches with the existing resource attributes, headers and `/api/apps/{key}/v1/{kind}` routes. Bind endpoints to the test network or loopback. Exercise two instrumented services with a known error, gauge and linked child span. Reserve a separate `stream` profile in this Compose file for T7, following `infra/compose.ops7.yml` with a new cluster ID, project-scoped volume and a distinct loopback port.
- Check: `python -m pytest -q tests/v92/test_collector.py` → all three signals observed, one corroborated edge, no join across scopes. Require a real collector for this check.
- Fallback: run a pinned native Collector against a loopback fixture when container networking cannot reach the receiver. Do not widen the console bind address.
- Commit: `V9.2.2: Verify Collector delivery to the local console`.

### T4 — V9.2.3: Measure the platform and import approved metrics
- Implements: R3. Depends on: T2. Risk: high.
- Files: `ops92/metrics.py`, `ops86/server.py`, `tests/v92/test_metrics.py`.
- Do: add loopback `/metrics` for acceptance, rejection, lag, queue depth, dropped events, processing latency and advisor fallback. Limit dimensions to fixed signal, status and transport categories. Map an explicit local Prometheus source to documented metrics, units, release and timestamps. Reject stale or ambiguous series. Never ingest platform counters as customer traffic.
- Check: `python -m pytest -q tests/v92/test_metrics.py` → scrape parses, no identifiers in labels, approved gauges match direct observations and invalid series never open incidents.
- Fallback: consume a bounded local export from the approved source instead of opening a query connection. Preserve timestamps and publish the same health counters.
- Commit: `V9.2.3: Expose bounded health metrics and ingest approved gauges`.

### T5 — V9.2.4: Discover and forward approved sources
- Implements: R3. Depends on: T2. Risk: high.
- Files: `ops92/sources.py`, `ops86/forward.py`, `tests/v92/test_sources.py`.
- Do: match local process metadata, supplied Compose manifests and read-only database exporter observations to registered service versions. Show unverified matches as candidates only. Follow file rotation and assign stable IDs using source identity, file generation and byte offset. Exclude command lines, environment contents and credentials.
- Check: `python -m pytest -q tests/v92/test_sources.py tests/v86/test_live.py` → rotation, truncation, restart and ambiguous service fixtures preserve scope, mask text and avoid duplicate IDs.
- Fallback: require explicit source-to-service mapping when metadata is unavailable; retain unmatched candidates as coverage gaps.
- Commit: `V9.2.4: Discover bounded sources and resume file forwarding`.

### T6 — V9.2.5: Add a durable outbox
- Implements: R4. Depends on: T2. Risk: high.
- Files: `ops92/outbox.py`, `ops86/forward.py`, `tests/v92/test_outbox.py`.
- Do: in streaming mode atomically persist masked records and file cursors before acknowledging receipt. Bound the spool by bytes and age; reject new writes explicitly when full. Persist the deduplication key and content digest. Separate queued, delivered and quarantined statuses. Never acknowledge a partial write.
- Check: `python -m pytest -q tests/v92/test_outbox.py` → forced restart before and after acknowledgement, duplicate retry, disk-full and ID conflict yield no silent loss or duplicate application.
- Fallback: use a single serialized SQLite writer with one transaction per record if batch checkpoint recovery fails.
- Commit: `V9.2.5: Persist scoped receipts and recover pending delivery`.

### T7 — V9.2.6: Add optional Kafka transport
- Implements: R2, R4. Depends on: T3, T6. Risk: high.
- Files: `ops92/stream.py`, `ops86/server.py`, `tests/v92/test_stream.py`.
- Do: wire `--transport direct|kafka` through `create_app` and both `Monitor` input paths, defaulting to direct. Follow `ops7/stream.py::relay` and `consume` using the existing Kafka client and T3 fixture. Use `aiops.telemetry.v1` keyed by namespace and contract, with signal kind in the envelope. This preserves ordering across logs, metrics and spans within an application. Keep independent consumer groups for archive and analysis. Commit consumed positions only after durable idempotent processing. Do not silently switch transports on outage.
- Check: `python -m pytest -q tests/v92/test_stream.py tests/v92/test_contract.py` → paired observations match across direct and a real isolated broker; restart between processing and offset commit causes no duplicate incident or review.
- Fallback: use a dedicated single-partition fixture and serialized consumer to validate correctness before parallel scaling. Report the throughput limitation.
- Commit: `V9.2.6: Relay validated events through optional Kafka`.

### T8 — V9.2.7: Isolate historical replay
- Implements: R4. Depends on: T6. Risk: high.
- Files: `ops92/archive.py`, `ops92/replay.py`, `tests/v92/test_replay.py`.
- Do: record original observation and availability times. Route explicit replays and events beyond the contract freshness limit (currently 30 s) to an isolated workspace with a virtual clock. Reject future timestamps. Record coverage gaps for retention loss. Never refresh event times to force acceptance.
- Check: `python -m pytest -q tests/v92/test_replay.py` → 60 s backlog and cross-release replay preserve historical ordering and leave live cases, approvals, forecasts and learning revisions unchanged.
- Fallback: replay a signed-off local masked export with its original timing metadata when the broker’s retained range is insufficient. Report missing intervals explicitly.
- Commit: `V9.2.7: Separate historical replay from live decisions`.

### T9 — V9.2.8: Verify consumer isolation
- Implements: R4. Depends on: T7, T8. Risk: high.
- Files: `ops92/stream.py`, `ops86/monitor.py`, `tests/v92/test_isolation.py`.
- Do: have exactly one authoritative projection per application; archive, learning experiments and advisor jobs consume read-only copies. Cap queues and record backpressure. Test slow inference, archive downtime, consumer restart and delayed deliveries. Send late records to T8, not `Monitor.detect`.
- Check: `python -m pytest -q tests/v92/test_isolation.py tests/v87/test_operations.py` → live detection continues during a stalled advisor, no duplicate decisions or replay-driven approvals, consumer lag visible.
- Fallback: isolate the slow consumer in a dedicated process with its own checkpoint instead of sharing the live worker pool.
- Commit: `V9.2.8: Isolate downstream jobs from live detection`.

### T10 — Compare load, outages and replay
- Implements: R2–R5. Depends on: T3, T4, T5, T9. Risk: high.
- Files: `docs/plans/v92-transport-study.md`, `lab92/study.py`, `tests/v92/test_study.py`.
- Do: freeze generator, target rates, machine limits, clean and impaired runs, retry budget and independent receipt checks before measuring. Use identical masked event tapes for both modes. Include a 60 s broker outage, process restart, duplicate and conflicting IDs, slow model, full spool and stale events. Record P50/P95 ingestion-to-decision delay, throughput, backlog age, recovery time, resource cost and per-scope discrepancies. Use `lab7/evidence.py` seals.
- Check: `python -m pytest -q tests/v92/test_study.py` then `python -m lab92.study run --study transport01` → sealed report accounts for every input. Require zero lost acknowledged events, duplicate decisions, cross-scope leaks and unauthorized actions; require parity on identical fresh inputs. Count rejected and quarantined records separately from processed records. Hold on any failure or inadequate evidence.
- Fallback: if saturation prevents the planned rate, publish the failed level and run a separately sealed lower-rate study. Never replace the original result or claim the higher rate.
- Commit: `V9.2: Measure delivery integrity and service limits`.

### T11 — Publish the delivery decision and handoff
- Implements: R1–R6. Depends on: T1, T10. Risk: low.
- Files: `docs/v92-telemetry.md`, `docs/evidence/v92-transport01.json`, `docs/ROADMAP.md`.
- Do: publish aggregate evidence, French Windows CMD startup and rollback steps for both modes, dependency costs, known limitations and `hold` or `review_only`. Record whether V9.3 may begin. Keep mutable stores, raw logs, provider keys, customer identifiers and schedules out of Git.
- Check: `python -m lab92.study verify --study transport01` → aggregate matches the published report and seals; `git diff --check` → clean.
- Commit: `V9.2: Publish transport evidence and storage handoff`.

## Subsequent release gates

| Release | Deliverables and exit decision |
|---|---|
| **V9.3 · storage and replay** | Benchmark SQLite against a PostgreSQL metadata adapter; compare Loki and the local masked log archive, then Tempo versus Jaeger on the same trace fixtures. Require point-in-time reconstruction, tenant isolation, bounded retention, deletion, backup/restore and rollback. Keep local storage if the measured benefit does not justify migration. |
| **V9.4 · automated MLOps** | Extend local MLflow publication to V7–V9 with source seals, denominators, inference cost and distinct detection, prediction, diagnosis and intervention metrics. Validate batch schema drift before fitting. Exercise Prefect retry and missed-run recovery. Repeated publication must be idempotent; tracker failure must leave live detection running. No automatic model promotion. |
| **V9.5 · agent evaluation** | Compare the V8.8 coordinator and a LangGraph candidate on identical scoped evidence. Track latency, coverage, citations, abstentions, invalid output, fallback frequency and cost. Require the [investigation targets](../ROADMAP.md#the-investigation-every-release-must-support) and a measured advantage before replacing the coordinator. |
| **V9.6 · delivery readiness** | Extend T1 with Docker Compose integration and outage tests, browser workflows, dependency scans, isolated release builds, versioned packages and rollback drills. Verify a clean installation and restoration on supported hosts without production credentials. Deployments require independent review. |
| **V10 · company pilot** | After shared-state qualification, exercise replica ownership, failover and rollback in kind before considering Kubernetes. Use Terraform only for an approved provisioning target. Require an owner, authenticated encrypted transport, least privilege, independent audit, recovery and load tests, and ≥30 days of read-only observation. No automatic change permission follows. |

## Final verification

1. `python -m pytest -q tests/v92 tests/v91 tests/v9 tests/v88 tests/v87 tests/v86/test_live.py` → all required checks pass, including isolated integration fixtures.
2. `python -m lab92.study verify --study transport01` → matching provenance and explicit release decision.
3. `git diff --check` → clean. Confirm no modifications to sealed experiments, `PFA`, earlier evidence or operational authority.

## Traceability

| Requirement | Tasks | Verification |
|---|---|---|
| R1 | T0, T1, T11 | CI matrix and baseline |
| R2 | T2, T7, T10 | Direct/stream parity |
| R3 | T3–T5, T10 | Collector, metrics and source fixtures |
| R4 | T6–T10 | Restart, replay, consumer isolation and receipts |
| R5 | T10, T11 | Sealed load study and decision |
| R6 | T0, T11 | Local startup, French guide and subsequent release gates |

**Out of scope for V9.2:** mandatory infrastructure for small deployments, replacement of the operator console, deployment to a customer, training on unreviewed replay, or any new remediation permission.
