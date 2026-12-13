# V7.5 — Reliable detection and early warning under telemetry loss

Type: FEATURE · [Product roadmap](../ROADMAP.md) · [V7 service contract](../../SPEC-v7.md)  
Executor: `run-plan` immediately after committing this plan, per user request. Work on `main`, one commit per task; local progress `docs/plans/v75-reliability.progress.md` excluded from Git. `PFA` stays at `071a43e`. Code baseline `90b72dc`. No changes to sealed V7 dependencies or V7 promotion decisions.

## Goal and scope

Measure whether the shop can detect the three existing incident families when telemetry is incomplete and warn about future order delays five to ten minutes early. Ship a **read-only shadow** path, a reproducible experiment and an operator decision. The path must be useful even if no forecast qualifies. A failed gate keeps the original monitor in place. Do not change active pages, permits, action timings or V7 labels. V8 retrieval, V9 interventions, new infrastructures and actual company deployments are separate milestones.

| ID | Requirement | Acceptance | Source |
|---|---|---|---|
| R1 | Preserve the incumbent and experimental boundaries | Original validation digest and Git diff unchanged; no authority path | Derived: scientific control |
| R2 | Distinguish healthy, anomalous, at risk, critical, degraded visibility and unknown | Freshness, missingness, late and duplicate tests, explicit reasons | User: visibility |
| R3 | Add earlier causal signals | Queue velocity, acceleration, deadline pressure, service time, demand, trend and robust baseline; prefix parity | User: prediction |
| R4 | Compare predictions fairly | Locked baseline and candidate on identical tapes, all episodes denominator, no test fitting | User: hybrid engine |
| R5 | Keep detection useful through partial loss | Three families, two regimes, clean/stressed, stable confirmation and false alert accounting | User: resilience |
| R6 | Detect changes in input distribution | Training-only reference bands and shifts, no automatic retraining | User: lifecycle |
| R7 | Deliver usable, bounded shadow scoring | Local read-only command on the actual projection, replay parity and no permission to act | Derived: operational integration |
| R8 | Publish an auditable release decision | Reuse by hash, holdout intervals, readable evidence, limits and next experiment | Derived: business handoff |

## Decisions before opening any new outcomes

- Use the existing Python 3.13 / NumPy / scikit-learn environment, no new dependencies. `lab7.workloads.generate`, `lab7.replay.simulate`, `lab7.truth.episodes` generate independent values and truth. `lab7.selection.{label,match,Notifications}`, `lab7.metrics.{indices,interval,page_metrics}`, `ops7.rules.Condition` define semantics, **not** thresholds to tune. `ops7.runtime.run_tick`, `lab7.evaluate`, `lab7.arms`, and `shop/telemetry.py` have sealed callers. Do not rewrite them. Read committed events via a read-only SQLite connection. No access to `observer.sqlite` or shop databases by the shadow detector.
- Study `reliability01`, fresh seeds from 1,100,000, all ten V7 profiles. Use 24 train, 12 calibration, 16 selection and 160 repetitions per profile on each of test and shift. Half of each development profile uses alternating traffic (odd repetition); only test uses steady base traffic, only shift the alternating base on holdout. Vary development and held-out load amplitude and degradation duration independently of signal generation. Include benign spike and self-recovery near misses. Same physical truth for clean and impaired input. Never select on holdout. Do not touch `artifacts/v7/studies/pilot0*`.
- **Delivery model:** 5 s bins published at their right edge; decisions see only already delivered bins, heartbeat age ≤10 s. For the paired loss replay drop every tenth bin, delay every seventh survivor 45 s (history only), duplicate every eleventh survivor by ID and suppress minutes 35–38. Keep worker-only gaps. Full ≥90%, partial ≥60% with a fresh heartbeat, otherwise unknown. Real-time gaps cannot prove recovery. Keep only completed bins available at evaluation. No fault/seed identifiers, schedules, current labels or unfinished job completion times in inputs.
- Primary detection comparison: reproduce V7's 90% availability requirement and confirmation rules; compare a new fallback monitoring path on identical delivered evidence. Use observed calls and success counts in 60 s. Retain 50 for full decisions. Partial estimates require ≥30 calls and estimated full-volume support ≥50 by observed interval fraction. Use confirmed completions >120 s and the observed oldest pending age/depth as corroboration; never infer lateness from an absent completion alone. Keep lower-confidence evidence explicit and advisory. Minimum sustained breach 30 s checkout, 60 s fulfilment, 120 s recovery. Unknown resets streaks, never closes an incident. Retain initial and ≥900 s reminder accounting. A real blackout prevents new notifications. Report all early, duplicate and false notifications against burden.
- Forecast each minute at ticks 900–5400. Compare frozen V7 selected boosting as a **diagnostic baseline** (deployment is disabled), a queue trend heuristic, and a depth-3 histogram booster on new features. V7 also receives loss; report `no coverage`, not a fabricated score. Train both clean and impaired variants of training tapes only, grouped by seed. Fit an independent sigmoid only with both classes and ≥20 distinct positive calibration runs. No hidden features or post-hoc thresholds. Freeze one model on selection; disable on failure. Use one or two consecutive qualifying ticks, five-minute cooldown, single credit for the next onset 300–600 s after publication, 660 s follow-up for negatives. A 1 s modeled publication lag is common to both forecasts; report virtual latency separately from measured runtime.
- **Gates** per regime, never pooled: ≥50 positive workloads, ≥30 days of usable exposure, <1 non-useful notification per usable service-day, ≥85% precision, ≥90% confirmed recall clean, ≥60% fallback detection recall stressed, ≥65% clean forecast recall. Require positive lower paired 95% recall gain for forecast versus V7 on both clean holdouts and no worse recall under impairment. Stressed forecasts also need ≥85% precision, exposure and burden compliance and ≥1 hit. Use 1,000 paired bootstrap draws within profile seeded 42, exclude empty draws explicitly. Report censored outcomes, coverage-conditioned recall, dropped input counts and drift. Partial or unmeasured real-time evidence cannot qualify production. Never activate or auto-promote. A negative study is a valid engineering outcome.

## Tasks

### T0 — Preserve V7 and lock the research boundary
- Implements R1. Depends on none. Risk: low. Files: local progress, `.gitignore`.
- Do: record branch, original eligibility, selected margin and `pilot02` validation digest; exclude `artifacts/v75/` and local progress. Preserve the ongoing independent V7 real-clock verification. No Git reset.
- Check: `git status -sb`, `python -m pytest -q tests/v7` → clean baseline before edits, no failures. `git rev-parse PFA` → `071a43e…`.
- Commit: `T0: Isolate reliability studies and progress`.

### T1 — Freeze fresh traffic cohorts
- Implements R1/R4. Depends on T0. Risk: high. Files: `lab75/protocol.py`, `tests/v75/test_protocol.py`.
- Do: implement immutable `Load`, `records`, `tape`, `freeze`, `study` with fixed settings above. Preserve service objectives, original base rates and ±10% independent rate and duration variation. Hash generator sources and recipes before outcome generation using `lab7.evidence`. Group splits by original seed, not by clean/stress copy.
- Check: `python -m pytest -q tests/v75/test_protocol.py` and `python -m lab75.protocol freeze --study reliability01` → 240/120/160/1600/1600 unique recipes, stable identities, no held-out outcomes.
- Fallback A: persist canonical recipe hashes instead of materialized job tapes; regenerate and check digest for each job stream.
- Commit: `T1: Freeze fresh demand and fault cohorts`.

### T2 — Normalize causal observations
- Implements R2/R3. Depends on T1. Risk: high. Files: `ops75/observations.py`, `lab75/telemetry.py`, `tests/v75/test_observations.py`.
- Do: implement `Bin`, `quality`, `project` and `deliver` for full, partial and unknown windows. Separate the replica adapter from the features; expose only timely signals including completed job age. Capture signal loss, duplicate and missing heartbeat evidence.
- Check: `python -m pytest -q tests/v75/test_observations.py` → equal prefixes under different futures, exact 10 s, blackout, out-of-order and duplicate behavior; no reading future truth.
- Fallback A: generate per-bin numeric summaries from sorted emitted transitions rather than retaining raw events.
- Commit: `T2: Normalize causal and impaired telemetry`.

### T3 — Add fallback detection and earlier features
- Implements R2/R3/R5. Depends on T2. Risk: high. Files: `ops75/detection.py`, `ops75/features.py`, `tests/v75/test_detection.py`.
- Do: implement `monitor`, `features`, `status` from the contract. Provide both full and fallback routes. Never promote uncertain evidence into a production page. Use robust deviation, backlog in seconds and rate changes plus missing indicators. Counters are interval-normalized only when observed.
- Check: `python -m pytest -q tests/v75/test_detection.py` → healthy spike, sustained slow-down, missing completion, blackout and recovery, partial checkout, six visibility states, prefix identity.
- Fallback A: use fixed rolling windows and order statistics instead of extrapolating across missing intervals; abstain where unsupported.
- Commit: `T3: Detect degradation without treating missing work as failure`.

### T4 — Train and lock one challenger
- Implements R3/R4/R6. Depends on T3. Risk: high. Files: `lab75/fit.py`, `ops75/forecast.py`, `tests/v75/test_fit.py`.
- Do: train 100 iterations, depth 3, learning rate .05, seed 42, no early stopping, no IDs. Compare a physical trend rule and calibrated model. Threshold grid fixed at raw score quantiles .80/.90/.95/.97/.98/.99/.995/.999/1 and model probabilities .1 to .9 by .1 when calibrated. Select best worst-case useful recall across clean/stressed under precision and burden limits, breaking ties on fewer warnings then simpler method; freeze disabled if none. Retain one diagnostic choice separately. Report leakage tests, train-only distribution bands and metadata. Hash feature order, thresholds, model and dependencies.
- Check: `python -m pytest -q tests/v75/test_fit.py` and `python -m lab75.fit freeze --study reliability01` → exactly 520 distinct development workloads, no test access, reload within 1e-6, no-op on unsupported samples.
- Fallback A: use uncalibrated margins if calibration unsupported. Do not display probabilities.
- Commit: `T4: Freeze selection-only robust warning policy and drift reference`.

### T5 — Compare on unseen workloads
- Implements R4/R5/R6/R8. Depends on T4. Risk: high. Files: `lab75/evaluate.py`, `lab75/metrics.py`, `tests/v75/test_metrics.py`.
- Do: verify both fits before opening holdouts. Match every primary and fallback outcome; bootstrap by tape, report exposure and unique opportunities. Preserve per-profile breakdown, calibration, anomaly/drift rates, and explicit go/no-go reasons per regime. Seal aggregate and compact matched counts; skip scoring when inputs are missing.
- Check: `python -m pytest -q tests/v75/test_metrics.py` and `python -m lab75.evaluate run --study reliability01` twice → identical seals, 3,200 matched independent workloads and 3,200 stress copies, no test fitting, explicit refusal under insufficient exposure or degraded quality.
- Fallback A: bound RAM by streaming batches of 16 and persist only redacted per-run statistics. If interrupted, verify checkpoint hashes or recompute complete batches. Never publish partial results.
- Commit: `T5: Publish paired detection and early warning evidence`.

### T6 — Run the same engine on committed shop data
- Implements R1/R2/R3/R7. Depends on T4. Risk: high. Files: `ops75/shadow.py`, `tests/v75/test_shadow.py`.
- Do: `python -m ops75.shadow inspect --study reliability01` reads the configured V7 platform database read-only using `profile.load_profile`, reconstructs only the past 15 minutes, and emits redacted JSON with visibility, input coverage, evidence ages, forecast, uncertainty and drift. Bound optional repeated observation with `--samples`. No database writes, notifications or actuator imports. Recompute once per eligible tick and never replay a stale decision as current.
- Check: `python -m pytest -q tests/v75/test_shadow.py` then the command above → certified feature parity on fixture and explicit fresh or unknown state on actual local data. Same database row counts on a stopped profile; missing input yields no action.
- Fallback A: use a read-only verified snapshot of the projection if live reads contend; mark snapshot age.
- Commit: `T6: Expose a read-only reliability shadow monitor`.

### T7 — Publish the business decision
- Implements R1–R8. Depends on T5/T6. Risk: low. Files: `docs/v75-results.md`, `docs/ROADMAP.md`, `README.md`.
- Do: link the plan, reproduction commands, measured deltas, trust boundaries, missed cases and next experiment. No raw events, model bundles, tokens or schedules in Git. Update local progress and push only `main`.
- Check: final verification below.
- Commit: `T7: Record V7.5 evidence and next release decision`.

## Traceability and final verification

R1 T0/T1/T6/T7; R2 T2/T3/T6/T7; R3 T2/T3/T4/T6/T7; R4 T1/T4/T5/T7; R5 T3/T5/T7; R6 T4/T5/T7; R7 T6/T7; R8 T5/T7. Run `python -m pytest -q tests/v75 tests/v7 tests/logml tests/logml_demo tests/lakehouse -rs`, `node --check ops7/static/console.js`, `git diff --check` and `git diff 90b72dc -- ops7 lab7 shop logml logml_demo`. Require no failures, explicit opt-ins and no changed sealed files. Verify local evidence reuse, remote `main` and unchanged `PFA`. The live V7.5 timing gate requires its own representative future shadow period; do not substitute virtual timings.
