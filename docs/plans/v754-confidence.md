# V7.5.4 — Confidence-aware prediction and stable recovery

Baseline `6ed4d1c`, `resilient01` release `c38e0a15f538cf8724f7b4284292607fe3aa6987096afa0c71490ece61202fd5`.
One bounded experiment, then V8 investigation regardless of qualification. Preserve
earlier sources, evidence, V7.5 fit and V7.5.3 ETA. Never issue permits or real
actions. The `stable01` study has its own namespace and no deployment path.

1. **Freeze** separate development (5,000,000+, 240 recipes) and test (5,100,000+,
   2 × 10 profiles × 120 replicates) populations. Vary transient duration, demand,
   ramp, shock length and recurrence. Reuse the two loss regimes and simultaneous
   probe outage from V7.5.3. Match clean and impaired observations by offer tape.
   Fit a smoothed self-clearance model on development observations only: drain to
   ≤10 jobs within 240 s with no onset in that interval. Evaluate forecasts without
   profile names, schedules, future receipts or reserve availability as inputs.
2. **Shadow**: show healthy/watch/warning/critical/confirmed and explicit unknown.
   Combine causal FIFO countdown, empirical ETA support, observed pressure and
   clearance risk. Keep uncertain alarms advisory, allow imminent fallback.
   Retain publication-based (0,60], (60,180], [300,600] matching, independent
   long-model diagnostics, one short success per episode and 300 s cooldown.
   Recheck partially observed gateway windows; never count a gap as healthy.
3. **Prospective shop**: one isolated 32-minute run with a benign load pulse,
   sustained pressure and 180 s of masked transport. Compare V7.5.3 concurrently.
   Reconcile all accepted and completed orders with signed receipts, attempts
   and business signals; require zero actions. Never substitute modeled lag for
   real time. A single run is insufficient for live qualification.
4. **Counterfactual service**: passive, V7.5.3 adaptive, conservative 1×300,
   extended 1×600, aggressive 2×300, staged 2→1 and predictive. New main policies
   have at most 600 worker-seconds, one lease and a 30 s setup with 240 s warning
   validity. No start before a detected page. Charge unused preparation and
   unavailable capacity (independent 10% failure). Use a causal queue projection
   to choose a schedule. Require low depth, stable sustainable throughput, demand
   headroom and low projected relapse risk for discretionary final release.
   Distinguish budget expiry from a successful release. Compare equal spend
   controls and report actual costs, late jobs and every adverse pair.
5. **Evaluate** both policies in 4,800 observations with 1 s virtual publication
   lag and independent truth, 900 s warm-up and 5,400 s end. Verify checkpoint
   provenance, cohort membership, receipts, page/forecast matching and ledgers.
   Report stratified paired 95% intervals (1,000 draws, seed 42), lead >30 s,
   per-profile false warnings and lost hits. Restrict recovery to 600 s from
   confirmation. Keep premature starts in costs but out of recovery credit.
   Count additional confirmed episodes vs passive identically for every arm.
6. **Publish** verified redacted evidence, French operating notes and roadmap;
   run regressions, check earlier seals and branches. No tuning on the test set.

## Decision locked before evaluation

For each regime: ≥50 positive runs and ≥30 usable days, primary initial short
precision ≥95%, recall ≥90%, <1 non-useful warning/day, detection recall ≥90%
clean and ≥85% impaired per family, precision ≥90% and <1 non-useful page per
service-day. Keep near, imminent and original early scores distinct. Require
representative live P95 <5 s after confirmation. Predictive recovery must save
≥30% vs passive, no extra episodes, no lost orders, no worse total late jobs
or mean restricted recovery than extended, and no unauthorized action. Missing
support or any failure means `hold`; even a pass permits review only.
