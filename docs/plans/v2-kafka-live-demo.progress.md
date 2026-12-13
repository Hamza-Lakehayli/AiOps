# Progress: V2 BGL live Kafka demo

Branch: no Git repository (per the plan; no repository initialized) | Baseline: `python -m pytest tests/logml -q` → 19 passed; Docker Compose 5.7.0 and Docker engine available.

## Tasks

| Task | Status | Attempts | Commit | Note |
| --- | --- | --- | --- | --- |
| T0 | DONE | 1 | — | Baseline tests 19/19; Compose 5.7.0; engine online; no `mon-bigdata` or Kafka container; only requested paths ignored. |
| T1 | DONE | 3 | — | Compose config valid; isolated Kafka 4.1.1 healthy; metadata and two nonce round trips passed. `mon-bigdata` absent; Spark left untouched. |
| T2 | DONE | 1 | — | Fixed clip and 30-minute warm-up prepared; fallback selection tested; read-only log query returns 4 events while separate episode iterator returns the reference. |
| T3 | DONE | 3 | — | Replay ordering/schema tests 6/6; real Kafka integration passed in 15.11s at the actual 60× clip cadence; producer acks and consumer values/seq matched. |
| T4 | DONE | 2 | — | Real MiniLM and frozen forests loaded; 03:24 live rule/structured/hybrid scores match V1 within 1e-5; runtime CSV access is denied in parity test; scoring tests 4/4. |
| T5 | DONE | 2 | — | API/service tests 3/3; run start/conflict/stop/restart, bounded event resync, broker 503, local JSON/origin guard, consumed-only scoring, delayed reference observer, and benchmark endpoint verified. |
| T6 | DONE | 6 | — | Mobile Lighthouse 100 across accessibility, best practices, SEO, and agentic browsing (38 passed/0 failed); 0 console errors; 360px document width 360; real browser Simulate/Stop/restart and broker-unavailable page verified. |
| T7 | DONE | 1 | — | Real Kafka integration + API E2E passed without skips; successful-run screenshot saved; presentation/stop/next-step guide written. |

## Requirement coverage

| Req | Tasks | Status | Evidence |
| --- | --- | --- | --- |
| R1 | T0, T1, T3, T7 | MET | Dedicated broker probe and non-skipped real Kafka/API E2E passed; no `mon-bigdata`, Spark unchanged. |
| R2 | T2, T3, T5, T7 | MET | Fixed 30-minute warm-up, historical clock, end, Stop and restart verified. |
| R3 | T3, T4, T5, T7 | MET | All-three V1 parity, consumed-only scoring, no runtime CSV read, and real API-to-Kafka E2E passed. |
| R4 | T5, T6, T7 | MET | Real browser Simulate/Stop/restart/error state, responsive layout, keyboard, Lighthouse and clean console passed. |
| R5 | T2, T6, T7 | MET | Full V1 benchmark separated from clip; honest offline fallback, guide and successful-run screenshot saved. |
| R6 | T7 | MET | Future application/crash/intervention/retraining milestone documented without selecting an app or reusing the BGL classifier. |

## Deviations and assumptions

- No Git repository exists. Following the plan, do not initialize Git; use this progress file as the execution record and avoid changing unrelated files.
- T0 found several unrelated containers running. Do not stop, modify, or reconfigure them.
- Docker Desktop is available, but no `mon-bigdata` container exists; `spark-jupyter` is stopped and must remain untouched. Use the plan's isolated broker.

## Blocked

- None.

## Log

- 2026-11-30 T0 IN PROGRESS; baseline pipeline tests 19/19 passed, V1 result artifacts are present, Docker Compose 5.7.0 works, engine context `desktop-linux` responds.
- 2026-11-30 T0 DONE; rerun `python -m pytest tests/logml -q` → 19 passed; `docker compose version` → 5.7.0. No `mon-bigdata` or Kafka container/image; unrelated containers left unchanged.
- 2026-11-30 T1 IN PROGRESS; use the plan's dedicated KRaft broker, bound to localhost.
- T1 recovery hypothesis (attempt 2): Kafka 4.1.1's Docker entrypoint requires `controller.quorum.voters` for its first static KRaft format; use `KAFKA_CONTROLLER_QUORUM_VOTERS=1@kafka:29093` and remove the bootstrap-server quorum variable.
- T1 recovery hypothesis (attempt 3): mounting the new named volume over the image's `/tmp/kraft-combined-logs` replaces its appuser-owned directory with a root-owned mount. Inspect the image's declared writable paths and place the Kafka log volume at an appuser-writable path instead; do not chmod or delete volumes.
- 2026-11-30 T1 DONE: `docker compose ... config --quiet` passed; `apache/kafka:4.1.1` healthy; `python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092` returned `KAFKA_ROUNDTRIP_OK` twice with one healthy replica. `mon-bigdata` absent; `spark-jupyter` untouched. Failed first-attempt broker volume `bgl-demo_kafka-data` retained, not deleted.
- 2026-11-30 T2 IN PROGRESS.
- 2026-11-30 T2 DONE: `python -m pytest tests/logml_demo/test_scenario.py -q` → 3 passed; `python -m logml_demo.scenario prepare` → `SCENARIO_READY`, fixed 02:49 warm-up, 03:19–03:34 visible clip and 03:24 comparison; real read-only SQLite query returned four log events and the separate episode iterator returned one 03:31:31 reference. Scenario JSON contains no scores or label fields.
- 2026-11-30 T3 IN PROGRESS.
- 2026-11-30 T3 DONE: replay unit tests 6 passed; real Kafka integration 1 passed without skip in 15.11s at 60×. Verified one-partition topic, ordered tick-before-boundary-log, sequence checks, exact consumed envelopes, `acked_logs=consumed_logs=3`, and terminal end.
- 2026-11-30 T4 IN PROGRESS; the 03:24 decision will be scored from only the pre-tick BGL events and compared to the frozen V1 trace.
- T4 recovery hypothesis (attempt 2): live events must be fed monotonically before their score tick; for cache correctness, aggregate by per-window message frequency while retaining only bounded-size encoded batches and the 10,000-entry persistent LRU.
- 2026-11-30 T4 DONE: `python -m pytest tests/logml_demo/test_scoring.py -q` → 4 passed including actual MiniLM + both hash-verified forests; the three new 03:24 scores matched `predictions.csv` within `1e-5`. Runtime test intercepts any open of `predictions.csv`; no matches allowed. LRU remains at most 10,000.
- 2026-11-30 T5 IN PROGRESS.
- T5 recovery hypothesis (attempt 2): route behavior is blocked at scenario validation before broker/lifecycle assertions; add `window_seconds=1800` to the fixture, and return a bounded service-unavailable response rather than an uncaught 500 for an invalid scenario.
- T3 recovery hypothesis (attempt 2): the schema-validation test must start with sequence 0 so its first failure is the added hidden event field, not a prior sequence gap.
- T3 recovery hypothesis (attempt 3): `publish_run` does not need an outer try/finally around the producer loop; dedent the bounded loop/flush block instead of retaining an empty cleanup clause.
- 2026-11-30 T5 DONE: `python -m pytest tests/logml_demo/test_api.py -q` → 3 passed. Tests cover 503/409, stop/restart, bounded event resync, local-origin/body checks, health/benchmark, consumed logs before score, and reference exposure only after the Kafka cursor. Lifespan stops and boundedly joins a running worker.
- 2026-11-30 T6 IN PROGRESS.
- T6 recovery hypothesis (attempt 2): the browser's only console error is its default `/favicon.ico` request; declare a local empty data favicon. Replace `Number.toFixed` in benchmark table with `Intl.NumberFormat("fr-FR")`, and translate the target description instead of displaying V1's English metadata.
- T6 recovery hypothesis (attempt 3): the first live attempt is inconclusive because Uvicorn was terminated by the harness's 120-second background command timeout while loading the frozen model; restart Uvicorn with a 10-minute allowance, then inspect health/run status and broker logs. Do not mislabel the prior incomplete attempt.
- T6 recovery hypothesis (attempt 4): repeated GET `/api/health` calls invoke full Kafka nonce round-trips and leave probe topics; call health once at page load and on an explicit start failure, while each POST `/api/runs` force-probes Kafka. Stream failures remain surfaced by the run state. Improve narrow progress label and log time legibility.
- T6 recovery hypothesis (attempt 5): Lighthouse's contrast failures all resolve to `--ink-faint` at 3.96:1; darken that one shared token enough to meet 4.5:1, remove the unnecessary aria-label override on the brand link, and add the required page description.
- T6 recovery hypothesis (attempt 6): the demo only needs polling while a run is active; stop the 750ms timer when idle or terminal, avoiding idle request churn while preserving relaunch on the Simulate handler.
- 2026-11-30 T6 DONE: Chrome exercised real run `5595d5f6…` over Kafka: 4 logs sent/consumed, 16 live scores, BGL reference revealed at 03:31:31, hybrid warning classified anticipated. Stop mid-run and restart-to-completion also passed. A second Uvicorn on 8766 with deliberately bad bootstrap showed a clear Kafka error and disabled Simulate. At 360px `documentWidth=360`; reduced motion respected; skip-link first Tab has 3px focus outline. Lighthouse mobile snapshot: 100 accessibility, 100 best practices, 100 SEO, 100 agentic browsing; 38 passed, 0 failed; console clear. Health polling reduced to one page-load check plus broker probe on each start.
- 2026-11-30 T7 DONE: standard suite `python -m pytest tests/logml tests/logml_demo -q` → 35 passed, 2 intentional opt-in skips. Real Kafka command with `LOGML_DEMO_REAL_KAFKA=1` → integration + E2E 2 passed, zero skips, 74.31s. It verified 4 sent/consumed logs, all 16 score ticks, 03:24 score parity, post-cursor reference, no predictions CSV runtime access, Stop and restart. Fresh broker probe passed; Compose is valid and `apache/kafka:4.1.1` is healthy.
- Captured `artifacts/demo/kafka-live.png` from a completed browser run after checking API status: `completed`, logs 4/4, 16 decisions, one revealed reference. Screenshot size 388,596 bytes. `docs/demo-kafka.md` includes the two-minute presentation and offline fallback.

## Final report

- DONE: 8 tasks. BLOCKED: 0.
- Requirements R1–R6: MET with evidence above.
- Deviations/assumptions: no Git repository initialized, per plan. Kafka 4.1.1 required static `controller.quorum.voters` and its image-owned `/var/lib/kafka/data` path; the failed first test volume was retained rather than deleted. Health checks run on page load and each explicit start; polling ceases for terminal/idle states to avoid idle Kafka probe-topic and request churn. V1 files/models/thresholds were not changed.
- Broker scope: isolated Compose project `bgl-demo`, broker on `127.0.0.1:29092`, healthy. No `mon-bigdata` existed; stopped `spark-jupyter` and unrelated containers remain untouched.
- Start: `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml up -d kafka`, `python -m logml_demo.scenario prepare`, then `python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765`; open `http://127.0.0.1:8765/`.
- Verify: `python -m pytest tests/logml tests/logml_demo -q`; real Kafka opt-in command is documented in `docs/demo-kafka.md`.
- Outputs: `docs/demo-kafka.md`, `artifacts/demo/scenario.json`, `artifacts/demo/kafka-live.png`, `artifacts/logml/report.md`.
- Interpretation: BGL predicts alert episodes, not crashes. The hybrid did not beat the simple rule on the full held-out test; the live clip is illustrative, not a general performance estimate.
