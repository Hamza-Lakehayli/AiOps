# V7.5.3 — Resilient detection and recovery optimization

Locked before `resilient01`. Baseline `0fdc270`, V7.5.2 verdict `hold`. New code and
outputs only in `ops753`, `lab753`, `tests/v753`, `artifacts/v753` and documentation.
No action transport, permits, operator writes, replacement of old fits or access to
observer data from the monitor. Preserve `PFA`. Advance to V8 investigation even if
this last dedicated detection experiment fails qualification.

## Tasks and acceptance

1. Lock this plan and a seeded manifest. Two populations (progressive and shock),
   10 profiles × 120 replicates each, seeds from 4,100,000. Normal service,
   self-clearing pressure, demand surge, gradual memory pressure, CPU saturation,
   pool exhaustion, network delays, retry storm, cascade and intermittent latency.
   Model the service effects of these faults; do not exhaust the host. Pair each
   with V7.5 loss, delay, duplication and outage. Independently interrupt the local
   progress path, including a shared outage. Compare with V7.5.2 on identical tapes.
2. Add a local read-only FIFO progress probe, independent of the telemetry transport,
   using operational state only. Sample every 5 s, increase to 1 s under pressure
   for stall evidence. Preserve 5 s decisions. Defer uncertain positives, recheck
   after visibility returns, never close on gaps. Count both saved and lost pages.
3. Keep the long model (0.8 × 2, 300 s cooldown); compare the queue ETA against
   an empirical ETA learned on separate development tapes (seeds from 4,000,000).
   Keep the queue rule as primary regardless of results. Expose confidence, remaining
   time and combined warning context. Score at publication in (0,60], (60,180],
   [300,600] separately and union once per onset; no credit for an urgency update
   in the interruption count. Virtual lag 1 s, warm-up 900 s, end 5400 s.
4. Exercise two new prospective isolated shop runs with different demand patterns,
   real publication times, signed receipts, checkout attempts, scoped business
   signal reconciliation and zero starts. Compare baseline concurrently. No
   substitution of offline estimates for real latency. Retain negative runs.
5. Offline only: compare passive, fixed (+30 s, 300 s), prepared (300 s) and
   pressure-dependent response on the same offers. Never start before a detector
   page. One bounded lease, at most 2 reserve workers × 450 s, check every 30 s
   for early release after sustained drainage. Charge preparation, unavailability
   (independent 10% draw), worker-seconds, late jobs and regressions. Compare
   recovery restricted to 600 s after independent confirmation; exclude premature
   starts from recovery only. No prevention claim.
6. Run and seal all 4,800 observations with bounded resumable workers. Report
   by regime and profile, stratified paired 95% bootstrap (1,000 draws, seed 42),
   blind seconds, useful notifications, exposure and customer harm. Verify pairing,
   costs, matching, identities and fingerprints before publishing aggregate JSON.
7. Publish French operator notes, results, roadmap and decision; run regressions,
   verify prior seals, push `main` and check `PFA`.

## Decision

Require ≥50 positive workloads and ≥30 observable service-days per family/regime,
≥90% detection recall (≥80% impaired), ≥85% forecast recall per horizon,
≥90% precision, <1 non-useful notification per service-day, representative live
P95 <5 s after confirmation. Require ≥30% restricted recovery improvement vs
passive, positive improvement vs prepared, no induced episodes, lost orders or
increase in aggregate late jobs vs prepared. Report extra capacity explicitly;
even success only permits review. Missing evidence or unmet targets means `hold`.
