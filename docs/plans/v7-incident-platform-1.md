# V7.1 — Working reference application and durable observation

Type: FEATURE · [Parent](v7-incident-platform.md) · [Specification](../../SPEC-v7.md). Commands use the project root. Phases share identifiers, scope and clocks; every step leaves the preceding checks usable.

### T0 — Establish the preservation baseline
- Implements: R1. Depends on: none. Risk: low. Files: `docs/plans/v7-incident-platform.progress.md`.
- Do: apply the parent repository rule. Record interpreter, `python -m pip check`, free ports, CPU, memory, disk, Docker status and SHA-256 of academic reports, ZIP, source files and V6 seals. Use `logml.detection_audit.verify_baseline` and `logml.v6_evidence.verify` on the 13 studies named in the V6 index, excluding the optional rebuild. Record missing research data independently of code failures.
- Check: `python -m pytest -q tests/logml tests/logml_demo tests/lakehouse -rs` and `node --check logml_demo/static/demo.js` → no failures; last full local baseline was 153 passed and eight opt-ins skipped. `python -c "from logml.detection_audit import verify_baseline; verify_baseline()"` → no drift on the research copy. Missing inputs require the intact copy, never regeneration of previous evidence.
- Commit: `Record V7 isolation and regression baseline`.

### T1 — Create a private lab profile
- Implements: R1, R4. Depends on: T0. Risk: low. Files: `ops7/profile.py`, `requirements.txt`, `.gitignore`.
- Do: implement `load_profile`, `init` and `check` per parent. Add the two direct pins and ignore V7 runtime/evidence and progress. `python -m ops7.profile init` creates only absent directories and opaque random identities for two service scopes, sources, lab workers, viewer, operator, approver and administrator; use ≥32 random bytes per secret. Restrict the local credential directory to the current user; refuse permissive storage. No implicit activation on restart.
- Check: `python -m ops7.profile init` twice, `python -m ops7.profile check` and `python -m pip check` → same identities, no printed credentials, mode `observe`, paths disjoint and dependencies consistent.
- Commit: `Isolate pilot configuration and credentials`.

### T2 — Implement identity, catalog and fake authorization
- Implements: R2. Depends on: T1. Risk: low. Files: `shop/gateway.py`, `shop/payments.py`, `tests/v7/test_payments.py`.
- Do: expose `create_app()` in both modules. Gateway `POST /session` authenticates the synthetic customer issued by the profile, `GET /products` lists three fixed SKUs and prices in integer cents. Payments `POST /authorizations` accepts only the orders identity and synthetic token enum `accept|decline|timeout_after_commit`. `authorize_once` persists a single response per request key and content digest, returning the committed result on retry after a timeout. No raw credentials in traces.
- Check: `python -m pytest -q tests/v7/test_payments.py` → rejected identities, altered prices, declines, concurrent duplicate keys and post-commit timeout/restart reconcile to ≤1 authorization per key.
- Commit: `Model authenticated shopping and idempotent fake payments`.

### T3 — Make accepted orders and queue claims durable
- Implements: R2. Depends on: T2. Risk: high. Files: `shop/orders.py`, `shop/worker.py`, `tests/v7/test_orders.py`.
- Do: implement `create_app`, `submit_once`, `claim_next`, `complete_once` and `get_status`. Persist pending intent before payment, resume the same authorization after failure, then atomically commit acceptance, job and append-only receipt. Serve internal `/orders` and `/orders/{id}` to gateway only. FIFO claim by acceptance sequence, 15 s renewable job lease, fenced completion, unique job per order and unique receipt per transition. Preserve original acceptance timestamps through reclaims. Standby disabled.
- Check: `python -m pytest -q tests/v7/test_orders.py` → process loss at each commit boundary, duplicate delivery, two claimants and expiry yield exactly one accepted job and completion; decline yields none.
- Fallback A: serialize claim transactions through a single orders-service writer and expose internal claim/complete endpoints to worker identities; retain the same fencing tests.
- Commit: `Persist order state and fenced FIFO processing`.

### T4 — Drive checkout from an independent client
- Implements: R2, R3, R6. Depends on: T3. Risk: high. Files: `shop/gateway.py`, `lab7/client.py`, `tests/v7/test_journey.py`.
- Do: add authenticated `POST /checkout` and `GET /orders/{id}` scoped to the customer. Implement `drive` with immutable offered times and keys, a 2 s client deadline, one retry with the same key and separate attempt/transaction counts. `lab7.client` records send, response, timeout and status times in its own store. Fetch signed, read-only acceptance/completion receipts from the orders service under an observer identity, never through detection APIs. No driver access to shop tables.
- Check: `python -m pytest -q tests/v7/test_journey.py` → successful order, duplicate, decline, timeout and merchant restart reconcile by key; conflicting body returns 409, unauthorized status read refused. The observer can see a failed request missing from application logs.
- Fallback A: use an authenticated append-only receipt export consumed by the observer after the run, retaining original receipt times and the same reconciliation.
- Commit: `Measure the checkout journey outside the detector`.

### T5 — Specify and validate the generic intake schema
- Implements: R3, R4. Depends on: T1. Risk: low. Files: `ops7/contracts.py`, `ops7/identity.py`, `tests/v7/test_contracts.py`.
- Do: implement strict `Batch`, `Event`, `Principal` and `authorize`. Use §5 fields; log `level,code`, metric `name,value,unit,interval_s`, span `trace_id,span_id,parent_id,dependency,duration_ms,result`, change `version,resource`, business `transaction_ref,stage,result,elapsed_ms`. Use registered enums, UUID event IDs, opaque references, optional trace IDs, UTC and finite nonnegative durations. Bind credential to registry; unknown keys fail. Reject before logging bodies. Enforce §2 role matrix server-side.
- Check: `python -m pytest -q tests/v7/test_contracts.py` → all five types round-trip, mixed scope, future skew, oversized or extra fields, spoofed identities and sensitive canaries rejected; no canary in captured errors.
- Commit: `Define scoped, minimized telemetry contracts`.

### T6 — Accept and spool events durably
- Implements: R3, R4, R5. Depends on: T5. Risk: high. Files: `ops7/api.py`, `ops7/store.py`, `tests/v7/test_intake.py`.
- Do: implement `create_app`, `accept_batch` and `quarantine` per §5. Require local host and scoped authorization header; reject foreign Origins for mutations. Validate size before JSON parsing, strip framework validation echoes. One transaction for idempotency and outbox. Limit 50 batches/s/source, 100,000 pending events per profile. `GET /health/live` returns process status only; authenticated `/health/ready` exposes component health, capacity, age and degraded flags.
- Check: `python -m pytest -q tests/v7/test_intake.py` → §5 response codes, replay, atomic mixed-batch rejection, storage failure, restart after acceptance, full-buffer refusal and no cross-scope reads.
- Fallback A: use a bounded local single-writer queue with per-batch durable acknowledgement and explicit overload refusal; never return 202 before commit.
- Commit: `Acknowledge only durable, deduplicated event batches`.

### T7 — Relay and project telemetry through an isolated broker
- Implements: R3, R5. Depends on: T6. Risk: high. Files: `infra/compose.ops7.yml`, `ops7/stream.py`, `tests/v7/test_stream.py`.
- Do: follow `infra/compose.kafka-demo.yml` with independent cluster ID, volume and host port 39092, internal controller/broker addresses, pinned `apache/kafka:4.1.1`, project `ops7-lab`. `python -m ops7.stream run` creates and validates the private topic with 24 h retention. `relay` marks delivered after broker acknowledgement. `project` disables automatic offset commits, persists scoped event IDs, availability time, payload and partition progress transactionally before synchronous offset advance. Back off on failure; account for poison records without payload retention. Do not reuse the single-partition validator.
- Check: `docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka` then `python -m pytest -q tests/v7/test_stream.py` and `python -m ops7.stream verify` → real round trip on all three partitions, replay after crash before both acknowledgement boundaries gives one projection per event, V6 topics untouched.
- Fallback A: if container startup is unavailable use an already provisioned dedicated loopback broker with a distinct cluster ID verified before writes. Otherwise run fake-transport tests and mark real stream checks blocked.
- Commit: `Deliver durable telemetry across restarts`.

### T8 — Instrument the shop and a second client
- Implements: R2, R3. Depends on: T4, T6. Risk: high. Files: `shop/telemetry.py`, `lab7/other_client.py`, `tests/v7/test_sources.py`.
- Do: `shop.telemetry` wraps shop application factories and worker entry points with request/span hooks and a bounded nonblocking exporter. Generate events from real requests, orders-service counters and worker heartbeats every 5 s. Never send future faults or observer labels. Emit deployments on startup. Expose arrival/completion counts, retry count, depth, oldest age, available worker slots and dependency health; use explicit `unavailable` for uncollected host gauges. A standalone report-rendering client must send all five types through plain HTTP with its own registry, no `shop` or `ops7` imports. Persist exporter drops and report gaps after recovery.
- Check: `python -m pytest -q tests/v7/test_sources.py` → same contract for two clients, no shop dependency in the platform, a stalled intake never blocks checkout, trace IDs propagate across gateway/orders/payment, receipt fields and secret canaries absent.
- Fallback A: attach telemetry through process-local adapters reading the shop's public counters and sanitized request hooks; preserve all five signals and fault isolation.
- Commit: `Instrument two independent applications through one contract`.

### T9 — Rehearse the live observation path
- Implements: R2, R3, R5. Depends on: T7, T8. Risk: high. Files: `lab7/stack.py`, `tests/v7/test_stack.py`, `docs/v7-observe.md`.
- Do: implement `python -m lab7.stack up|status|smoke|down` with fixed local entry points, PID ownership and bounded shutdown of only processes it launched. Use isolated profiles, start dependencies before gateway, include `ops7.stream run`, load the wrapped application factories and enable later components via explicit flags. `smoke` exercises both sources, 100 checkouts, repeat of ten keys and one deliberate decline. Reconcile the client ledger, receipts, stream projections and current pending count. Document installation, scopes and a worked event in French.
- Check: `python -m pytest -q tests/v7/test_stack.py` and `python -m lab7.stack smoke` → 100 unique successful orders, one distinct decline, no duplicates, all five event types per source, zero unaccounted accepted IDs after drain. `python -m lab7.stack down` → owned processes only stopped.
- Fallback A: provide a foreground supervisor launching the same fixed entry points and a separate smoke CLI against its verified profile if detached process ownership cannot be established.
- Commit: `Rehearse continuous multi-source observation`.

**Exit:** a live local checkout and second producer can be observed and reconciled without inference or intervention. Continue with [V7.2](v7-incident-platform-2.md).
