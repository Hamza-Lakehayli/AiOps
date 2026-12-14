# V8.5 — Continuous local learning

Feature, baseline `e8d1315`. Freeze before `learning01`. Extend the standalone
V8.4 CLI, preserving its checksum, decision and no-history fallback. No provider,
raw message store, production action, or modification of sealed studies.

1. **V8.5.1 — Patterns.** Read the same scoped JSON-lines contract and accept
   optional learning-exclusion flags. Keep only allowlisted structural tokens and
   masked variables. Track template frequency and adjacent transitions in event
   order, breaking chains on gaps. Bound windows, templates, transitions and
   retained revisions. Test changed identifiers, unknown templates, reordering,
   delayed deliveries and version isolation.
2. **V8.5.2 — Behaviour.** Score completed, non-overlapping UTC minutes before
   learning. Group by contract digest, service, six-hour season and traffic
   (<60 or ≥60 readings/min). Require ≥20 readings and all four 15 s quarters,
   ≥8 reviewed healthy minutes per baseline; retain up to 64 per group.
   Use robust medians and MAD bands with minimum margins. Missing evidence,
   documented faults, anomalous windows, exclusions, truncation and unreviewed
   periods never enter the healthy reference. Reject incomplete windows at EOF.
   Use local quarantined summaries and explicit health verification, not labels
   inferred from silence. No automatic promotion.
3. **V8.5.3 — Feedback.** Distinguish a proposed cause, independent confirmation,
   recorded action and verified result. Only a separately confirmed label can
   train the shadow case-frequency challenger. Count each incident once.
   V8.3 corrections are proposals only, and must not be automatically joined
   to an unrelated V8.4 application. Provide inspect, export, deletion/reset
   and rollback of learned revisions. Reject stale writes and contract mixups.
4. **Comparison.** In isolated temporary lab state use two document contracts
   and 20 chronological repetitions per application (seeds from 8,500,000).
   Keep training and held-out incident identities disjoint. Compare unchanged
   V8.4, baseline-only and confirmed memory on the same streams. Include gradual
   benign drift, different loads/seasons, changed IDs, unknown patterns,
   sequence changes, sparse data, telemetry loss, exclusions, an unseen
   sub-threshold slowdown, a documented incident and an eight-hour fault.
   Report novelty precision, alert coverage, false alerts per eligible day,
   detection delay and label accuracy including abstentions. Do not tune on tests.
5. **Release.** Require zero raw identifiers persisted, zero cross-release
   matches, no healthy reference change from the eight-hour fault, and no
   automatic action. Report differences and prior limitations, including
   exposure. Synthetic workloads can exercise learning only in the isolated
   lab, not warm an operator's reference. Independent field evidence and no
   regression in alert burden remain required before promotion. Publish
   aggregate evidence, French CMD instructions and results; verify previous
   suites, `main` and `PFA`.
