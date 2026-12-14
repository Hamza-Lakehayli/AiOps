# Phase 1 — Reliable signals and decisions

Type: FEATURE · [Parent, requirements and scope](operator-readiness.md) · Executor: `run-plan` · Progress: `docs/plans/operator-readiness.progress.md` (untracked)

### T0: Pin the baseline
- Implements: R1, R12 (enabler). Depends on: none. Risk: low.
- Files: `docs/plans/operator-readiness.progress.md` (excluded), `docs/operator-readiness-baseline.md`.
- Do: run `git status --short --branch` and `git rev-parse HEAD`. Start from a clean tree containing these plan files. If the only untracked files are this review, plan index and five phase files, start `git switch -c plan/operator-readiness` and include those planning documents in a separate preparatory docs commit. For other work use a clean worktree without copying `.env` or private data. Otherwise create that branch directly, or resume the existing plan branch. Exclude progress via the repository-local git exclude file. Record test and optional service availability in the baseline document, without identifiers or secrets.
- Check: `python -m pytest -q tests -rs --tb=short` → baseline here 407 passed, eight integration skips; record any difference. `git status --short` after commit → clean.
- Commit: `Record operator readiness baseline and verification scope`.

### T1: Keep fresh, comparable confirmation streaks
- Implements: R1. Depends on: T0. Risk: high.
- Files: `ops86/monitor.py` (`detect`, `ingest`, `sample_host`, `present`, `remove`), `tests/readiness/test_signals.py`.
- Do: first reproduce 404/12 ms then 200/750 ms at 500 ms, and two 503s 22 s apart, using `tests/v86/test_live.py` helpers as patterns. Require no confirmed latency in the former and no confirmation in the latter. Track pending onset by app/service and normalized signal family (transport, HTTP 4xx, HTTP 5xx, threshold metric, documented signature or mechanism). Only advance on a matching family. Use the rule identity rather than a translated label for metrics. Keep 2 samples for apps, 3 for host; reset across >10 s for probes/host, >60 s for streams, on unknown direct data or on reversal of measurement time. Use measurement AND receipt gaps. Do not count repeated delivery of one event; preserve different requests at the same timestamp. Ignore unrelated explanatory logs. Use the same gap on the 3 healthy readings and displayed streak. Clean up on removal/restart.
- Check: `python -m pytest -q tests/readiness/test_signals.py tests/v86/test_live.py tests/v87/test_discovery.py tests/v91/test_operator.py` → cases above, adjacent 503/502, consecutive timeouts, host counts and normal recovery pass.
- Fallback: keep the existing service-keyed counters and store the family and last measured instant beside `onsets` instead of introducing per-rule counters. Keep the same reset checks.
- Commit: `Require fresh corroboration before opening or closing a case`.

### T2: Surface sustained changes inside an active case
- Implements: R1. Depends on: T1. Risk: high.
- Files: `ops86/monitor.py` (`detect`, `present`, `review_state`), `ops86/static/signals.js` (`incidentDetails`), `tests/readiness/test_signals.py`.
- Do: preserve immutable confirmation, citations, original proposal and ID. On any mismatching direct signal immediately clear authorization freshness. After the same family count as T1 store a bounded `current_signal` with category, measurement time, field, value and applicable threshold; label « Signal actuel » versus « À la confirmation ». Do not present the old proposed remedy as applicable to the new symptom. Require fresh corroboration before re-enabling a previously contradicted plan. Keep restart behavior for a case with no recorded contradiction. Clear current signal on recovery. Do not create another active case for the same service.
- Check: `python -m pytest -q tests/readiness/test_signals.py tests/v91/test_operator.py tests/v91/test_guidance.py` → 2 slow + 4 fast 503 readings show the new failure, one case, original evidence intact, suspended review through restart, then 3 healthy close.
- Fallback: retain a single latest confirmed change in the case body instead of a transition history; never rewrite `evidence`.
- Commit: `Expose symptom changes without rewriting incident evidence`.

### T3: Explain the probe and rate denominators
- Implements: R2. Depends on: T1. Risk: low.
- Files: `ops86/monitor.py` (`Application.describe`, `ingest`), `ops86/static/live.js` (`appsTable`, `liveCharts`), `tests/readiness/test_signals.py`.
- Do: retain contract `error_rate` as defined in `ops84/stream.py`; expose separate one-minute failed-probe count and denominator using the direct probe predicate (transport or ≥400, count each check once). Keep transport separate from real response statuses in UI. Label probe rows « Échecs sonde » with counts, distinguish rolling contract errors from failed requests, label non-probe server errors 5xx. Show n/N, not 0% for no data. Explicitly describe a rolling rate confirmation even if the last request succeeded. Keep the 20-sample minimum and 2% contract.
- Check: `python -m pytest -q tests/readiness/test_signals.py tests/v91/test_impact.py` → 2/2 failed 404 probes, 0 actual 5xx; 1/30 above 2% with last status 200; missing status not a success. `node --check ops86/static/live.js` → exit 0. Inspect `#home` and `#apps` on the T14 fixture for denominators.
- Commit: `Separate failed health checks from rolling server error rates`.

### T4: Carry comparison operators through forecasts
- Implements: R3. Depends on: T0. Risk: high.
- Files: `ops86/monitor.py` (`update_predictions`), `ops86/forecasts.py` (`update`), `ops86/predictions.py` (`outlook`, `first_signal`).
- Do: preserve the five-element stream tuple used by `lab87/demo.py` as `>=`; allow a sixth comparator from `rule["breach"]`. Keep the exact threshold; apply the comparator consistently to reached, crossed, settlement, and matching a forecast to the first breach. Include comparator in new records and forecast identity. `>` at equality is at the boundary with no positive ETA, neither reached nor crossed. Do not rewrite historical rows. Check manually with the routing CPU example from the review before T5 locks it in tests.
- Check: `python -m pytest -q tests/v87/test_operations.py tests/v91/test_incident_predictions.py` → existing lifecycle and frozen attribution pass. Run `python -c "from ops86.predictions import outlook; print(outlook('a','s','cpu_ratio',.9,[(10,.9)],10,None,comparator='>')['state'])"` → `insufficient`, not `reached`.
- Fallback: normalize the tuple to an internal rule object at entry to `Forecasts.update`; keep the optional keyword `comparator` on `outlook`.
- Commit: `Respect strict thresholds in forecast outcomes and incident matching`.

### T5: Suppress unsupported direction and duplicate sample counts
- Implements: R3. Depends on: T4. Risk: high.
- Files: `ops86/agent.py` (`projection`, `covered`), `ops86/forecasts.py` (`update`), `tests/readiness/test_forecasts.py`.
- Do: require six distinct instants, at least 10 s coverage, ≤10 s gaps and fresh last point. Collapse equal-time gauges to last received before sorting; do not discard actual breaches from crossing checks. Keep the existing two rising halves and 180 s cap, require positive change over the last three distinct points and no decline on the last interval. Preserve the first raw warning for the six-point rising fixture. Only propose after ≥10 s sustained imminence on fresh measurements. Cover T4 with `dispatch.md` at .85 → .90 → .91 and a `>=` control. Distinguish an inconclusive reversal from verified recovery.
- Check: `python -m pytest -q tests/readiness/test_forecasts.py tests/v86/test_live.py tests/v87/test_operations.py tests/v91/test_incident_predictions.py` → reversed 89→84→80 and two distinct timestamps abstain, 66 s/6 s legacy ETAs and comparator cases pass.
- Fallback: reject ambiguous equal-time gauge groups for projection only; retain raw on-time samples for crossing detection.
- Commit: `Require a recent rising trend on distinct samples`.

### T6: Measure warning value against independent outcomes
- Implements: R4. Depends on: T1, T5. Risk: high.
- Files: `lab_readiness/evaluate.py`, `tests/readiness/test_evaluate.py`, `docs/early-warning-evaluation.md`.
- Do: freeze the review's gradual, abrupt, short ramp, plateau, reversal, gap, mixed HTTP and sustained failure fixtures. Generate a separate deterministic holdout (seeds 100–119, ±1 percentage point jitter on CPU, ±5 ms HTTP; development seeds 0–19). Replay the baseline endpoint heuristic as a frozen reference and the actual monitor in temporary workspaces with controlled monitor, learner and journal clocks. Keep truth in a separate scorer using the source schedule and response outcomes, never the detector's own labels. Evaluate first raw watch, actionable proposal and confirmed detection separately. Match one warning to one same-source breach within 180 s after publication, count duplicates, misses, warning lead and lead left after 30 s setup. Count unobserved intervals separately; report false warnings per covered hour, precision, recall, denominator, confirmation delay and coverage by type. Report zero-denominator metrics as unavailable. Include the published SQL replay and benign-drift limitation as separate evidence.
- Check: `python -m pytest -q tests/readiness/test_evaluate.py` → no future leakage, duplicate matches or credit for gaps. `python -m lab_readiness.evaluate` → deterministic report; clean ramp warns before 80 s, step has no advance notice, plateau has no true crossing. Document worse metrics as well as gains; no field accuracy claims.
- Fallback: use pre-generated paired JSON-compatible in-memory tapes with a pure event-time scorer if the full collection loop cannot use a fixed clock. Call `Monitor.ingest`/`detect` and `update_predictions` directly, never replace the candidate with a mock.
- Commit: `Measure warning lead and noise on independently labeled timelines`.

### T7: Reject obsolete forecast approvals at write time
- Implements: R5. Depends on: T5. Risk: high.
- Files: `ops86/monitor.py` (`review_state`, `decide`, `update_predictions`), `ops86/forecasts.py`, `tests/readiness/test_freshness.py`.
- Do: under `Monitor.lock`, compare the forecast with accepted samples for that service and field, including intervening breaches. Invalidate eligibility in `present` when newer data awaits evaluation. Re-evaluate the affected stream at approval, then look up the same ID and pending state again. Reject with existing conflict handling if the signal has eased, crossed, gone stale or changed band away from imminent. Never resurrect an expired approval or execute a command. Keep refusal for pending plans.
- Check: `python -m pytest -q tests/readiness/test_freshness.py tests/v87/test_operations.py tests/v91/test_operator.py` → 250..410 by 10 ms at 2 s then 15 ms at +1 s cannot be approved even without a collector tick; sustained rise still permits a single review, no authority.
- Fallback: mark scoped forecasts dirty on ingest and block approval until the next completed projection cycle; verify the same stale denial and later valid approval.
- Commit: `Recheck current forecast evidence before accepting review`.

### T8: Withdraw obsolete reserve estimates
- Implements: R5. Depends on: T0. Risk: low.
- Files: `ops9/shadow.py` (`Planner`), `ops86/monitor.py` (`ingest`), `tests/readiness/test_freshness.py`.
- Do: after validation, a newer measurement of depth or age without a qualifying window clears that service's estimate and continuity. Do not allow late windows to resurrect it. Ignore unrelated gauges, rejected events and other services; require three new qualifying windows. Keep the 10 s age bound, setup budget and active incident exclusion.
- Check: `python -m pytest -q tests/readiness/test_freshness.py tests/v9/test_prevention.py` → depths 45/48/52 with ages 35/39/43 at 3 s spacing yield an estimate; 0/0 without a window withdraws it immediately. No effect on another service.
- Commit: `Withdraw reserve estimates when queue evidence changes`.

## Phase exit

`python -m pytest -q tests/readiness tests/v86 tests/v87 tests/v88 tests/v9 tests/v91` → green. Save the T6 report and check any seal drift against the baseline in a separate clean checkout; do not reseal old experiments. Continue with [phase 2](operator-readiness-2.md).
