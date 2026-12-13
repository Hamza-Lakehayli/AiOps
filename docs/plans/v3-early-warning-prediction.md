# V3 — Earlier warnings from the logs we have

Type: FEATURE · model evaluation and replay  
Executor: `run-plan`, after explicit execution request. Progress: `docs/plans/v3-early-warning-prediction.progress.md`.

## Goal

Determine whether the logs already available contain enough information to warn **before** an event, with useful lead time and a manageable false-warning rate. Start on the existing BGL corpus, where an experiment is executable now. Its target remains a **future BGL alert episode**. A `FATAL` line is an observed log level, not independent evidence of a server crash. Actual crash prediction needs separately confirmed failures from the target application.

| ID | Requirement | Acceptance evidence | Source |
| --- | --- | --- | --- |
| R1 | Use existing logs to predict a future event using only information available at decision time. | Causality tests and real feature audit; the selected replay and its scores play no role in fitting. | User |
| R2 | Test whether a model gives more useful warnings than a simple rule. | Side-by-side results at the same validation false-warning budget; count useful lead, late warnings, and missed episodes. | Derived: a warning must arrive in time to matter. |
| R3 | Make the experimental model reproducible and capable of fresh replay. | Frozen manifest, one-command train/evaluate entry points, batch/replay parity, and a report whether or not the model wins. | Derived: existing live demo and reproducibility. |
| R4 | Define the evidence needed to predict actual application failures. | Separate readiness decision with an explicit data gap and application validation gate. | User: “failure”; BGL alone cannot establish it. |

## Evidence and experiment design

- V1 used a 30-minute history, one-minute decisions, and a 10-minute forecast. On its chronological test, the severity rule anticipated **23/155** covered episodes versus **5/155** for the hybrid under the original scoring policy. The current dashboard's example was selected to illustrate a warning; it is not a model-selection sample.
- Start with Python and the existing pinned NumPy/scikit-learn in `requirements-logml.txt`. Use the frozen cohort, temporal bounds, decision keys, and independent episode files in `artifacts/logml/`. The previously reported V1 test period has already been examined and is now a **retrospective comparison**. Do not call it virgin holdout or use it for tuning. Reserve this specification before running that comparison. An independent replication dataset is required before changing the live default.
- BGL decision at minute `t`, per location: predict the **next episode onset** with `0 < onset − t < 600 s`. Preserve the V1 split purge. Exclude decisions during an active episode, including its exact onset and last labelled second, from all candidates and metrics. At least **60 seconds** of lead counts as actionable in this exploratory BGL experiment. Do not reuse that lead or horizon for OCR without measuring its intervention time.
- A **covered** episode has at least one eligible decision with 60–599 seconds of lead; report both covered-episode recall and recall across all episodes in the split, together with the denominator and the fraction covered. Apply identical decision keys to all variants.
- Compare **30-minute severity-count rule**, **weighted logistic regression on the nine V1 structured features**, and **weighted logistic regression on the same nine features plus the first six counts from a 5-minute window** (total logs and counts of `WARNING`, `SEVERE`, `ERROR`, `FATAL`, `FAILURE`). Recent counts and 30-minute counts let the model distinguish recent bursts from older activity. Use zero for the six recent counts when that window is empty. Use `StandardScaler` fit on train only, `class_weight="balanced"`, `C=1`, `solver="lbfgs"`, `max_iter=2000`; fit on all eligible training decisions. No embedding or hyperparameter sweep in this pass.
- Apply a **300-second per-location cooldown** to all variants. Tune the rule and both model thresholds on validation only: maximize covered-episode actionable recall subject to **at most one non-actionable warning per monitored location-day**, then break ties by lower warning count and higher threshold. Try distinct scores for the integer rule and up to 51 nearest validation-score quantiles for each model, plus an explicit disabled policy. A monitored location-day is a unique `(location, UTC date)` with at least one eligible decision. Credit one actionable warning per episode; label other emitted warnings as late (1–59 s), duplicate (eligible lead but already credited), or unmatched (no target in horizon). All three count toward that budget and are also reported separately.
- Fit and select the best learned candidate using train/validation only. If validation scores tie after budget and threshold selection, prefer the smaller model. On the retrospective test, flag the learned candidate for **independent replication** only if it anticipates more covered episodes at a non-actionable warning rate no higher than the re-thresholded rule, and stays within the budget. Otherwise keep the rule and report the failure mode. Report paired uncertainty by resampling whole BGL locations (1,000 draws, seed 42; compare both variants in each draw). Report the 95% percentile interval for actionable recall difference, and mark a result exploratory if the interval includes zero or if fewer than 10 locations contribute covered episodes. Report average precision for *future onset*, distinct from the minimum-lead alert policy.

## Tasks

### T0 — Verify and record the baseline
- Implements: R1–R3 (enabler). Depends on: none. Risk: low.
- Files: `docs/plans/v3-early-warning-prediction.progress.md`.
- Do: check Git status. In a repo, use branch `plan/v3-early-warning-prediction` and preserve existing work. If there is no repo, do not initialize Git; track checkpoints in the progress file. Run the V1 and demo tests. Record the exact manifests and input paths. Check for independently labelled application runs in the workspace and record what exists; do not infer labels from project specifications or severity strings.
- Check: `python -m pytest tests/logml tests/logml_demo -q` passes (real Kafka opt-in tests may be skipped). Confirm `bgl.sqlite`, `splits.json`, `decisions.{train,validation,test}.jsonl`, and `episodes.{train,validation,test}.jsonl` under `artifacts/logml/`. Treat missing data as an evidence blocker; refer to `docs/logml-pilot.md` for the existing production command.
- Commit: `chore: record early-warning experiment baseline`.

### T1 — Build causal features and labels
- Implements: R1, R3. Depends on: T0. Risk: high.
- Files: `logml/early_warning_data.py`, `tests/logml/test_early_warning_data.py`.
- Do: expose `iter_feature_rows(events, ticks)` and `iter_labelled_rows(artifacts, split)`; emit `(location, tick, features, next_onset_or_none)` in location/tick order. Reuse `logml/windows.py::iter_decisions` at 1,800 and 300 seconds and join on the exact tick. Use persisted V1 decision keys, not new decision times; verify 30-minute features match the persisted row before applying the v3 eligibility filter. Join the next onset from the split episode file, never from text or severity. Use SQLite read-only and process one location at a time. The feature function must accept no labels or benchmark artifacts. Add a `python -m logml.early_warning_data audit --artifacts artifacts/logml --split validation` entry point reporting key alignment, excluded in-episode decisions, positive decision count, total/covered episodes, contributing locations, and monitored location-days.
- Check: `python -m pytest tests/logml/test_early_warning_data.py -q` covers exact `t`, `t−300`, and `t−1800` boundaries, split purge, active-episode filtering, future-event invariance, and absent recent logs. Run the validation audit; require zero alignment errors and positive/negative decisions. Do not set the covered count equal to the V1 count: the useful-lead and ongoing-episode rules differ.
- Fallback A: if live derivation of the 30-minute features does not align, use the persisted structured rows for the retrospective audit, derive the six recent counts by bounded timestamp lookup, and block T4 unless the replay feature path achieves parity. Do not silently drop mismatched keys.
- Commit: `feat: build causal BGL early-warning inputs`.

### T2 — Implement evaluation before fitting
- Implements: R2. Depends on: T1. Risk: high.
- Files: `logml/early_warning_metrics.py`, `tests/logml/test_early_warning_metrics.py`.
- Do: implement `evaluate_warnings(rows, scores, threshold, episodes)` and `select_threshold(rows, scores, episodes)` using the rules above; reuse the V1 quantile pattern in `logml/models.py`. Represent a disabled policy as `threshold=None`, since unseen scores could exceed the maximum validation score. Compute coverage and all-episode statistics from the independent episode keys `(location, onset)` and the set of eligible decisions with useful lead; never substitute labelled-window count for episode count. Return per-location aggregates for paired bootstrap, preserve lead times, and emit an audit row for each warning. A late warning can still consume cooldown, even though it does not earn credit.
- Check: `python -m pytest tests/logml/test_early_warning_metrics.py -q` checks 59/60/599/600-second boundaries, cooldown at 299/300 seconds, single credit per episode, disabled policy on unseen scores, and bootstrap pairing.
- Fallback A: if optimized threshold evaluation does not match the fixtures, use a chronological reference loop over locations and candidates; optimize only after reproducing its outputs.
- Commit: `feat: evaluate warnings by useful lead time`.

### T3 — Freeze and compare the candidates
- Implements: R2, R3. Depends on: T1, T2. Risk: high.
- Files: `logml/early_warning.py`, `tests/logml/test_early_warning.py`, `docs/bgl-early-warning-results.md`.
- Do: implement `train` and `evaluate` subcommands. `train` reads train/validation only; write `artifacts/logml/early-warning/manifest.json` with status, target, feature order, scaler means/scales, coefficients/intercept, thresholds and disabled flags, validation-selected candidate, input hashes for train/validation, package versions, and protocol. Use JSON so fresh scoring does not require loading arbitrary pickle. `evaluate` verifies that manifest and reopens the test only after freeze; write results JSON and per-warning trace under the same subfolder. Document the comparative report and decision, including usable lead, late warnings, missed episodes, AP, paired uncertainty, and actual false-warning rates. Reports must label the comparison retrospective; do not make a new cutoff based on test performance.
- Check: `python -m pytest tests/logml/test_early_warning.py -q`; fixtures fail on test access during training, mismatched manifests, or single-class training. Then run `python -m logml.early_warning train --artifacts artifacts/logml` and `python -m logml.early_warning evaluate --artifacts artifacts/logml`. Expect the baseline and both models on identical test keys, with manifest frozen first. If data is insufficient, emit a clear finding and leave the production demo unchanged.
- Fallback A: if full training exceeds memory, use all positive windows plus a deterministic 5:1 sample of negative training windows (seed 42) for both models, write the sample policy to the manifest, and keep every eligible validation/test decision. If convergence still fails with `max_iter=2000`, mark the model unevaluable rather than tuning on the test.
- Commit: `feat: freeze and compare BGL early-warning candidates`.

### T4 — Prove the candidate can score fresh logs
- Implements: R1, R3. Depends on: T1, T3. Risk: high.
- Files: `logml/early_warning.py`, `tests/logml/test_early_warning.py`.
- Do: add `replay --artifacts artifacts/logml --scenario artifacts/demo/scenario.json` to score the prepared single-location clip from ordered SQLite events and minute ticks. Emit every nonempty visible tick as JSONL with timestamp, raw scores, and threshold status; benchmark eligibility (excluding ongoing episodes) stays evaluation-only because the replay scorer does not know the ground truth. Read the new manifest only; never read labels, results, or saved predictions during replay. Keep the existing browser's V1 Simulate and model manifest intact. All experimental scores must identify the BGL target, even if a model is sent to independent replication.
- Check: `python -m logml.early_warning replay --artifacts artifacts/logml --scenario artifacts/demo/scenario.json` emits fresh scores and reaches the clip end; `python -m pytest tests/logml/test_early_warning.py -q` verifies batch/replay score agreement within `1e-6` on shared eligible ticks, denies prediction and label file opens during replay, and checks that changes to logs at or after `t` cannot change the score at `t`.
- Fallback A: if the clip lacks eligible shared decisions, validate parity with a deterministic SQLite fixture containing pre-tick history and boundary cases, then report the clip comparison as unavailable; do not substitute frozen scores.
- Commit: `feat: verify early-warning scoring from replayed logs`.

### T5 — Record the real-failure readiness gate
- Implements: R4. Depends on: T0. Risk: low.
- Files: `docs/bgl-early-warning-results.md`.
- Do: add an “Application failure readiness” section and preserve it when recording the results in T3. Record the inventory from T0 and the proposed OCR worker from `SPEC-v3.md`. Before any actual-crash training, select the app with the project owner, verify worker OOM using runtime evidence and independent service availability, and capture completed healthy runs as well as failed ones. Log observations before the admission decision (candidate page pixels, current concurrency, active pages and arrival/completion rates), isolate labels by worker instance and run, and keep related workload seeds/runs in the same split. Measure minimum intervention lead and freeze the forecast horizon and false-warning budget on development/validation. Evaluate prediction before testing automated action; a separate paired admission-limit experiment must measure service survival **and** completed jobs.
- Check: the section explicitly states whether independently labelled application runs are present, lists the evidence required to begin, and assigns no actual-crash result to BGL. If the app or evidence is missing, report `APPLICATION_FAILURE_DATA_NOT_READY`; that does not block the BGL experiment.
- Commit: `docs: define the application failure validation gate`.

## Final verification and traceability

| Requirement | Tasks | Final evidence |
| --- | --- | --- |
| R1 | T0, T1, T4 | Existing input manifests, causal fixtures, and replay with no label or score-file reads. |
| R2 | T0, T2, T3 | Reproducible validation-frozen rule/model comparison, lead-time counts, false-warning rates, and uncertainty. |
| R3 | T0, T1, T3, T4 | `audit`, `train`, `evaluate`, and `replay` commands run; frozen JSON manifest; `python -m pytest tests/logml tests/logml_demo -q` passes. |
| R4 | T5 | Explicit application readiness gate with independent evidence and a separate intervention experiment. |

**Outside this execution:** tuning on the published BGL test, replacing the default Kafka/dashboard model, implementing the OCR app, mutating infrastructure, or claiming crash prevention. A stronger BGL result would justify a second evaluation, not a deployment.
