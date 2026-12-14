# Phase 3 — Measured prevention and release checks

Type: FEATURE · [Parent and requirements](operator-readiness.md) · Executor: `run-plan` · Progress: `docs/plans/operator-readiness.progress.md` (untracked)

## Decision under test

Can a **single temporary FIFO consumer**, requested from current measurements and removed on recovery, reduce missed job deadlines before an incident? Only a disposable local queue is eligible. The existing `lab9.sandbox` compares fixed batches and `lab9.study` uses its own signal. Neither alone tests the decision path used by `ops9.shadow.Planner`. Keep both original experiments reproducible.

### T18: Freeze a workload and independent scoring contract
- Implements: R11, R12. Depends on: T0. Risk: low.
- Files: `docs/fifo-readiness-protocol.md`, `lab_readiness/workloads.py`, `tests/readiness/test_workloads.py`.
- Do: before candidate runs, freeze a versioned protocol and deterministic FIFO arrivals, service demand, telemetry masking and truth receipts. Deadline 90 s per accepted job (`knowledge/cold-start/renderer.md`), normal worker 1 job/s, one reserve of the same capacity. Publish 5 s windows. Run 120 s normal, 240 s test and 360 s recovery, then drain to completion. Offer 0.6 jobs/s normally; use 1.6/s sustained, a linear ramp from 0.6 to 1.8/s across the first 120 test seconds then hold, a 20 s burst at 1.8/s, a 90 s self-clearing burst at 1.4/s, and normal controls. Derive integer counts with a fractional carry; jitter arrival instants within the interval by at most 0.1 s without reordering. Use disjoint development seeds 2100–2109 and holdout 3100–3129. Pair each input unchanged through arms and missing-telemetry variants (blind from seconds 175–210); record checksums. Repeat sustained load with an unavailable reserve. Scenarios, future arrivals and outcomes never enter controller inputs.
- Do: score accepted vs unique completed IDs and correct result digests, jobs late, episodes with any late job, time to first late job, detection and approval times, lead remaining after 30 s setup, setup + worker cost, unnecessary starts on no-late controls, added failures, withdrawal reason and recurrences within 120 s. Define a prevented episode only if untreated misses and the paired trial has none. Use the same deadline comparator throughout, recording the exact compiled operator. Keep timing-based smoke checks separate.
- Check: `python -m pytest -q tests/readiness/test_workloads.py` → stable checksums, no seed overlap, same offers despite gaps, no future data in observations, independent duplicate/omission/wrong-digest rejection.
- Commit: `Freeze FIFO intervention workloads and independent outcome scoring`.

### T19: Connect observed pressure to a bounded disposable worker
- Implements: R11, R12. Depends on: T7, T8, T18. Risk: high.
- Files: `lab_readiness/controller.py`, `lab_readiness/worker.py`, `tests/readiness/test_controller.py`.
- Do: create a temporary `Monitor` with renderer policy, synthetic clock shared by learner and journal and no network collector. Derive depth, age, throughput and arrivals from observed worker progress only; send `queue_window` via `Monitor.ingest`, then read eligible `snapshot()["reserve_estimates"]`. No direct access to study labels. Make a lab-only offer bound to scope, service version, signal time and trial ID. Re-evaluate current estimate, matching scope, remaining lead >30 s and no active incident at approval. Invalidate on contradiction, gap, refusal, expiry, duplicate approval, shutdown or restart. Recheck pressure at activation after setup; withdraw if stale or contradicted. Never turn `Monitor.decide` into a worker launch.
- Do: implement a single temporary consumer for the trial queue with a hard stop at `min(worker_seconds,300)` from activation. Require no new claims after stop; finish in-flight jobs once. Stop on three healthy samples (age and depth declining below their thresholds and arrivals ≤ primary capacity), empty queue, operator stop, stale evidence, invalid receipt, missed progress for 10 s with work waiting, or expiry. One activation per run. Emit a timestamped lifecycle with signal, offer, decision, setup, active, withdrawal, verification and observed outcome. Reuse `lab9.sandbox.Witness` patterns and `lab9.sandbox.task`; only code inside `lab_readiness` owns this disposable target.
- Check: `python -m pytest -q tests/readiness/test_controller.py tests/v9/test_prevention.py` → telemetry alone produces a valid offer on persistent pressure; benign, depleted, stale, missing capacity and wrong version abstain. Simultaneous decisions yield one worker at most, stalled worker retires, no lost jobs, no lab route on normal server.
- Fallback: use a deterministic event-driven FIFO worker with independent receipt verification for the full timeline; require the existing threaded sandbox as a separate mechanical check in T20. Label simulated and wall-clock results separately.
- Commit: `Exercise a leased reserve from actual monitor estimates in isolation`.

### T20: Compare benefit, cost and response delay
- Implements: R11, R12. Depends on: T19. Risk: high.
- Files: `lab_readiness/trial.py`, `tests/readiness/test_trial.py`, `docs/evidence/fifo-readiness.json`.
- Do: provide `--verify` for paired deterministic evaluation from the frozen protocol and `--smoke` for default-timing `lab9.sandbox.Sandbox` pressure, benign and stall mechanics. Compare passive, reactive (first observed deadline breach), simple feedback (three successive growing samples with positive throughput and arrivals > throughput, same setup/budget/withdrawal), and T19. Use human response delays 0, 15 and 45 s, validating the latest matching signal at approval; a delay is not authorization. Simulated approvals belong only to this harness. Publish aggregates by profile, delay and coverage. Count impaired variants as paired repeats. Independently recompute each score from receipts. Include candidate nonstarts, failed starts, costs and extra late jobs; report 95% paired bootstrap intervals by workload seed using 1,000 resamples with seed 731. Store aggregates only.
- Do: report `hold` unless all receipts reconcile, no added late episodes vs passive, no unauthorized starts, no starts on normal controls, positive lower bound on paired late-job reduction vs passive in sustained/ramp combined at 15 s under full coverage, and no more late jobs or unnecessary starts than feedback at that delay in either coverage regime. Insufficient exposure or any incomplete verification means `hold`. Passing gives `candidate_for_independent_trial` only. Do not adjust thresholds on holdout.
- Check: `python -m pytest -q tests/readiness/test_trial.py` → tampered results fail; deliberately inferior policy returns hold. `python -m lab_readiness.trial --verify` → reproducible checksums, reconciliation and explicit verdict. `python -m lab_readiness.trial --smoke` → benign abstains, stalled worker withdraws, pressure reconciles both lanes; report actual timings without fixed performance assertions.
- Fallback: run deterministic arms sequentially with a virtual clock and stream receipt verification per pair to bound memory. If wall-clock checks fail, report the failure and keep hold.
- Commit: `Compare monitor-driven prevention with passive and feedback policies`.

### T21: Distinguish a proposed check from a verified action
- Implements: R11, R12. Depends on: T16, T20. Risk: low.
- Files: `ops86/static/live.js` (`preventionList`, `labView`, `studyView`), `ops86/static/signals.js` (`planView`, `recoveryView`), `docs/v9-prevention.md`.
- Do: label operational records « Vérification immédiate », « Prévention à étudier », « Décision enregistrée · non exécutée » and « Rétablissement observé » according to available facts. Do not imply that review fixed anything. Label the existing fixed-batch sandbox separately from the new telemetry trial. Keep the one-plan confirmation dialog, freshness recheck and refusal path. Document new trial commands, verdict, timing limitations, stalls, refusal and next independent validation in French. Keep aggregate results outside the live workspace.
- Check: `node --check ops86/static/live.js` and `node --check ops86/static/signals.js` → exit 0. `python -m lab_readiness.console --port 18792` → closed cases never claim a repair; `python -m lab9.demo --port 18793` → lab status distinguishes withdrawal from verified improvement.
- Commit: `Separate operational decisions from measured lab outcomes`.

### T22: Verify the software checkpoint and publish the FIFO decision
- Implements: R1–R12. Depends on: T2, T3, T6, T17, T21. Risk: high.
- Files: `README.md`, `docs/live-monitoring.md`, `docs/operator-readiness-results.md`.
- Do: run the final matrix below. Publish actual commands, environment, counts, held-out metrics, skips, known gaps, example French questions, scope limits and decision. Put `python -m ops86.server --advisor nvidia` next to offline startup; explain that an existing `--advisor local` process retains that setting until its owner restarts it. Include how to set the conversation provider and how to verify that a model result was actually accepted. No key values or service data in reports. Keep the development roadmap linked.
- Check: all final checks below recorded; `git diff --check` → clean. Inspect `git status --short` after commit → clean except independent user work.
- Fallback: verify sealed studies in a detached clean baseline worktree with their original local inputs, report unavailable inputs explicitly and run tracked-fixture tests at the candidate revision. Never modify sealed artifacts. External skips leave integration readiness unverified.
- Commit: `Publish operator workflow and evidence-based readiness decision`.

## Software checkpoint (follow with T28 and T36)

1. `python -m pytest -q tests -rs --tb=short` → zero failures, no unexplained new skips. In the provisioned Kafka/MinIO/Spark test environment run the opt-in tests using the existing environments from `docs/demo-kafka.md`, `tests/logml_demo/test_kafka_integration.py` and `tests/lakehouse/`; log any not run.
2. `python -m lab_readiness.evaluate` and `python -m lab_readiness.trial --verify` → repeatable input identities, honest warning and action metrics, decision explained. `python -m lab_readiness.trial --smoke` → reconciled isolated workers. No network needed.
3. `python -S -m lab88.replay`, `python -m lab91.compare --verify`, `python -m lab9.study verify --study reserve01`, `python -m lab9.audit`, `python -S -m lab9.transfer` on original inputs → baseline 120 reads, 16 snapshots, original V9 release, 2,176 pairs, zero transfer actions. Report candidate code fingerprint differences separately.
4. `python -m ops8.nvidia probe` and `python -m lab88.demo --port 18791 --advisor nvidia` → record provider status, latency, acceptance and fallback for ranking, impact and resolution on both catalog and facturation. Do not turn variable network outcomes into deterministic test assertions. Recheck `--advisor off` with « Règles locales » selected.
5. `python -m lab_readiness.console --port 18792` → complete the T17 journey. Recheck all primary and secondary links, group selection after refresh, cited claims and narrow screens. Check browser errors and unexpected requests. Shut down only the test instances created for these checks.

## Exit boundary

Even a passing lab candidate needs a separately operated application with an independent completion witness, a read-only observation period, matched untreated controls, explicit target authorization, reversible limits, audit and an owner before deployment. If the performance gate fails, keep the simpler benchmark and publish the loss. Continue with [historical replay](operator-readiness-4.md) and [live verification](operator-readiness-5.md). A disposable queue demonstration is not proof of crash prevention.
