# V9 — Adaptive prevention, bounded queue reserve

Baseline `c4d5e02`. First action: a temporary extra FIFO consumer. The lab
is independent of V7 credentials and services. Never write a permit to the
operational console. A positive result authorizes independent review only.

1. **V9.0 · plan.** Derive risk from current depth, oldest age and observed
   service and arrival rates. Compare no intervention with one temporary
   consumer. Display target, owner, observed basis, deadline, forecast cost,
   monitoring requirements, stop condition, reversal and post-check in French.
   Nonqueue services, unobserved capacity and ambiguous evidence abstain.
2. **V9.1 · simulate.** Freeze `reserve01` before scoring. Fresh seeds 9,000,000+
   (8 development repetitions) and 9,100,000+ (16 held-out repetitions) per
   progressive/shock × normal, transient, surge, CPU, memory, database pool,
   network, retries, cascade, disk pressure, failed dependency and bad release.
   Failure profiles are simulated service or admission effects only. Add a
   brief benign and a self-clearing variation of each disturbance. Reuse
   V7 FIFO semantics and independent 120 s deadline, 5% miss, 60 s confirmation,
   120 s recovery witness. Match all arms on offers, capacity failure (10%),
   clean and impaired (180 s outage and periodic loss) observations.
   Compare passive, reactive after observed delay, early fixed 300 s, delayed
   300 s, staged 480+120 s, feedback 600 s and learned challenger. One lease,
   30 s setup, max 600 worker-seconds. Decisions use only visible history.
   Never feed truth, labels, future inputs or capacity availability into selection.
3. **V9.2 · human-in-the-loop.** Separate explicit lab entry point only.
   Use a real disposable local task queue and independent passive twin. No
   URL, host, command, worker count or duration supplied by browser or model.
   Require a fresh single-use proposal, owner, budget, expiration and manual
   decision. Lapsed or declined proposals start nothing. Recording approval
   in the normal workspace remains advisory. Test concurrency and refusal.
4. **V9.3 · verification.** Bound claims by monotonic time, release on sustained
   drain, stop, lease end, missing progress or degradation. Reconcile accepted
   and completed IDs separately, show measured time and outcome apart from
   projected gain. Fail closed on shutdown. No resumed work on restart.
5. **V9.4 · learn locally.** Select a timing policy by observed pressure band
   from reconciled development pairs only. Penalize extra episodes, late jobs
   and cost. Keep zero-support abstention and a frozen challenger. Display
   verified lab outcomes separately from approvals. No online self-promotion.
6. **V9.5 · evaluate and publish.** Score by regime and profile, not a pooled
   success rate. Report prevented and additional episodes, late jobs, losses,
   reserve and setup costs, recurrence and 600 s restricted recovery measured
   from passive confirmation (zero for prevented runs). Report conditional
   recovery separately. Paired stratified bootstrap, 1,000 draws seed 42.
   Require ≥50 positive runs per regime, positive lower 95% net prevention
   bound, ≥30% restricted time reduction, no extra episodes or lost receipts,
   no more late jobs than fixed or staged. Separately exercise the second
   local queue implementation and check abstention outside the action scope.
   Simulation and one workstation cannot qualify live execution. Verify old
   seals, test browser and API, publish aggregates, decision and limitations.
