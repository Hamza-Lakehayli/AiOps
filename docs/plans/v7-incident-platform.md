# V7 — Reusable incident platform and reference shop

Type: FEATURE · Companion to the [product specification](../../SPEC-v7.md). **Design only until execution is requested.**  
Executor: `run-plan` · Local progress record: `docs/plans/v7-incident-platform.progress.md`, created only at execution.

## Goal and interpretation

Implement option C: a reusable service contract and a separately operating shop as the first client. Validate continuous detection before prediction; qualify prediction before attempting reserve service. A lab pass is not authorization for company infrastructure. Done means an operator can inspect a real local checkout incident, trace its evidence and explain a response or refusal, with independent data proving the reported outcome. A scientifically negative result completes the study if all tests and refusal paths pass.

Read the specification and all three phase files first. The section numbers below refer to `SPEC-v7.md`. Commands are proposed acceptance commands from the project root, not existing V7 tools or completed checks.

## Requirements and traceability

| ID | Requirement | Acceptance check | Source | Tasks |
|---|---|---|---|---|
| R1 | Run V7 independently of the academic system | V6 seals and prior suite survive final verification | Derived: preserve baseline | T0, T1, T29 |
| R2 | Process checkout and fulfilment with durable receipts | Retry, timeout and restart yield one payment and job per accepted order | User: reference shop | T2–T4, T8, T9 |
| R3 | Collect five signal types from independent clients | Both clients work through the same contract; no code imports across applications | User: reusable monitoring | T4–T9 |
| R4 | Enforce access boundaries and data minimization | Invalid, foreign and unauthorized requests yield no data or side effects | User: company use | T1, T5, T6, T12, T18, T20, T23, T27 |
| R5 | Survive data and process failures | Crash recovery, stale status, replay, load and outage checks in §9 | Derived: robustness | T6, T7, T9, T10, T19, T21, T28 |
| R6 | Detect customer-impacting incidents | Compare published alerts with independent truth for three families | User: detection | T4, T10–T12, T14, T16, T19 |
| R7 | Forecast delayed orders from causal features | Frozen methods, equal inputs, both cohort verdicts and telemetry stress | User: prediction | T10, T13–T16 |
| R8 | Investigate and explain incidents without delegating control | Supported and conflicting causes, advisor timeout and invalid-output checks | User: agents | T13, T17, T18, T22 |
| R9 | Control one reversible prevention action | Freshness, independent approvals, denial, idempotence, stop and expiry enforced | User: prevention | T20–T25, T27, T28 |
| R10 | Measure benefit, service harm and cost | Compare five paired strategies and separate mitigation, flag ineligible trials | Derived: credible claims | T14, T24–T26 |
| R11 | Give operators an actionable console | Two-width browser review including refresh, scope, review and refusal | User: operations | T12, T18, T23, T27 |
| R12 | Provide reproducible operational handoff | Fresh recovery drill, release decision and integration instructions | Derived: company use | T19, T26, T28, T29 |

## Existing system and change boundaries

Investigation on this Desktop copy: no `.git` repository. **Do not initialize Git, reset files or delete work.** Record task titles, checks and hashes in the progress file instead. Only in an existing clean repository use `plan/v7-incident-platform` and one task commit per title. Store mutable lab data under `artifacts/v7/state/` and sealed studies under `artifacts/v7/studies/<study-id>/`. Use a new study ID on changed inputs.

| Existing touchpoint | Callers and trap | V7 decision |
|---|---|---|
| `logml_demo/emitter.py::build_scenario`, `replay.py::EnvelopeValidator`, `broker.py::probe` | `service.py::RunService`, `tests/logml_demo/test_emitter.py`, `test_lakehouse_source.py`, `test_demo_e2e.py`; finite ordered replay and a one-partition probe | Use as test patterns only. Continuous producers need scoped identities, retries, independent event clocks and a durable outbox. |
| `logml_demo/api.py::create_app`, `service.py::get_events`, `prevention_lab.py::PreventionLab` | `logml_demo/static/demo.js`, `tests/logml_demo/test_api.py`, `test_prevention_lab.py`; bounded local replay and recorded fixtures | New application and UI, separate identity and cursor state. Copy the stale-cursor recovery idea, never the lab authority. |
| `logml/prevention_loop.py::run_arm`, `prevention_policy.py::Controller`, `prevention_metrics.py::pair` | `prevention_benchmark.py::{run,replay}`, `logml_demo/prevention_lab.py::recompute`, `tests/logml/test_prevention_{loop,policy,metrics,benchmark}.py` | Preserve simulated stalls and V6 qualification. V7 labels customer deadlines, and needs durable cross-process fencing. |
| `logml/prevention_selection.py::Notifications`, `prevention_detector.py::WorkerDetector`, `qwen_agents.py::LocalQwen`, `logml_demo/qwen_worker.py::QwenWorker` | V6 qualification, `prevention_advisor.py`, `qwen_role_audit.py`, dashboard and corresponding tests | Reuse concepts only. No V6 model, notification threshold, label, prompt or authorization transfers to V7. |
| `logml/v6_evidence.py::{publish,verify}` | V6 experiment CLIs, `logml_demo/rehearse.py` and lab service | Follow atomic staging and hash verification. Hash V7 paths explicitly; a self-reported hash is not authorization. |

Change only files named in the tasks plus local progress and generated V7 evidence. Leave `logml/`, `logml_demo/`, `lakehouse/`, prior tests, existing Compose definitions, `SPEC-v4.md`, the PFA reports, archives and all V1–V6 data read-only. No new service shares a V6 topic, cluster, model registry or run ID. No real integrations or external actions during execution.

## Fixed engineering choices

- Toolchain observed: Python 3.13.0, SQLite 3.45.3, Docker Compose v5.7.0, Node v25.1.0. Keep `requirements.txt` as the only host installation entry point. Use its existing FastAPI 0.141.1, Uvicorn 0.52.1, confluent-kafka 2.12.2, NumPy 2.4.4, scikit-learn 1.9.1 and pytest 9.1.1. V7 directly uses Pydantic 2.13.4 and HTTPX 0.28.1; pin these installed versions in T1. No new ML runtime or remote model. Python namespace packages follow `logml_demo/`; tests in `tests/v7/`. Static HTML/CSS/JS, no frontend build.
- `shop/`: gateway 8780 with identity and catalog modules, orders 8781, fake payments 8782, primary and standby consumers. `ops7/`: intake and console API 8770, relay, projection and decision services. `lab7/`: workload driver, independent observer and evaluation runner. Bind IPv4 loopback only; process boundaries use authenticated HTTP or the isolated event stream. Only the shop accesses shop storage. The standby checks a narrowly scoped permit endpoint; the platform cannot call arbitrary shop URLs.
- One local SQLite WAL database per owning domain (orders/jobs, fake payments, platform, evaluator). Short explicit transactions, unique constraints, schema version, bounded busy retries, no network I/O while holding a write transaction. Use a private Kafka lab broker, one telemetry topic `ops7.telemetry.v1`, three partitions keyed by scope/service, one consumer group `ops7.project.v1`. The broker carries sanitized events only. Keep authority and receipts out of the topic. Single-node durability limits are binding.
- Use `OPS7_HOME` default `artifacts/v7/state`, `OPS7_BOOTSTRAP` default `127.0.0.1:39092`, `OPS7_MODE` default `observe`, `OPS7_ADVISOR` default `off`. Generated random credentials live outside the project under the current user's private local profile; only their IDs and digests are stored in the registry. No secret values in output, archives, URLs or tests. Refuse paths inside prior artifacts. Only the lab profile is runnable here.
- Every CLI has `--help`, a nonzero exit on incomplete data or integrity failure and machine-readable results. Negative scientific verdicts exit successfully with explicit reasons. Default tests run without services; real-service checks must fail, not skip, when explicitly enabled. Handoff and UI in French; code and identifiers in English.

## Integration details that span tasks

- T1 provisions separate identities for the synthetic customer, gateway, orders, payments, primary, standby, observer, each source and the five human roles. Add a second operator for race checks. Use per-process credential files and service-specific verifier digests. T3 exposes `GET /internal/receipts?after=<sequence>` to the observer only, returning ordered job keys, transition times and a scoped integrity tag over each receipt. The observer never holds a key that can change the shop.
- T8 registers gateway, orders, payments, fulfilment and report rendering as distinct sources. Emit heartbeats and current payment pool usage (in-flight authorizations / concurrency limit of 16). Only independently emitted, minimized business events go into telemetry. T9 installs lab-only workload controls in the wrapper for T19. The private harness drives them, never the operations API. Fault settings cannot appear in observable IDs. Real service clocks are never accelerated.
- `pilot01` is a collection of independent seals. T14/T15/T16/T19/T24/T26/T28 write `protocol/`, `fit/`, `validation/`, `soak/`, `trial-protocol/`, `effects/`, `drill/` respectively under `artifacts/v7/studies/pilot01/`. Verify predecessor seals and hash computational dependencies, not later UI changes. T14 fixes the generator and private tape schema; T15 supplies the common publication helper for later steps. T24 hashes the executable policy before observing effects. T26 may not alter that policy, retrain or reselect using trial outcomes.
- T18 serves explicitly allowlisted assets when installed and the minimal view otherwise. T19 wires `ops7.runtime` to `lab7.stack` and exposes the scoped revision stream used by T23. T23 registers routes in `ops7.api.create_app` and runs reconciliation through its lifespan. T27 needs no new server routes. Health, investigations, approvals and emergency disable must work without an advisor.
- Gate scope is per service, environment and incident family. For the standby, require fulfilment's clean and stress results plus observed runtime latency. A missing result blocks qualification. No endpoint may switch modes; explicit activation requires a separate local administrative procedure. Only isolated unit-test fixtures may exercise fabricated permits.

## Tasks in order

1. [V7.1 — T0–T9: two applications, telemetry and recovery](v7-incident-platform-1.md).
2. [V7.2 — T10–T19: detection, forecasting and incident operations](v7-incident-platform-2.md).
3. [V7.3 — T20–T29: bounded intervention, verification and release](v7-incident-platform-3.md).

## Final verification

Run T29 from a clean lab profile. Compare the baseline and current V6 evidence by hash; run the legacy suite, `python -m pytest -q tests/v7 -rs`, `node --check ops7/static/console.js`, and all explicit real-broker, live-shop, isolation and recovery checks in the phases. Read the resulting release report: `software`, `detection`, `forecast`, `prevention`, `recovery`, `external_pilot` must be separate verdicts. `external_pilot` remains `requires_owner_review`. Report denominators and evidence links for every gate in §9. Do not grant a passing verdict from mocks, skipped checks, accelerated wall clocks, missing baselines or an ineligible trial.

## Out of scope

The separately approved company deployment in §10, real money, public hosting, cloud migration, orchestration changes, production remediation and retraining on private customer data. No unattended executor may sign off those decisions.
