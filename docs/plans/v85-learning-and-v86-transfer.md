# V8.5 and V8.6 — Learning and transfer gates

Type: FEATURE · Future phases after the V8.4 reference is frozen.

## V8.5 — Learn locally without poisoning the baseline

| Phase | Depends on | Implementation boundary | Acceptance experiment |
|---|---|---|---|
| V8.5.1 | V8.4 stream contract | Mask identifiers before discovering bounded templates, frequencies, transitions and novelty by application/release. Keep a cold-start path and an explicit reset. | Replay chronological streams with unseen IDs, new templates, delayed events and version changes. Measure novelty precision, memory growth and raw identifier retention (target zero). |
| V8.5.2 | V8.5.1 | Keep candidate observations quarantined until healthy. Exclude outages, suspected anomalies, confirmed incidents, missing data, maintenance, deployments and synthetic tests. Track support and confidence per regime. | Compare against V8.4 on gradual drift, seasonal traffic, sparse traffic and prolonged failures. Require that an eight-hour fault cannot redefine healthy behaviour. Show coverage, false alerts/day and detection delay. |
| V8.5.3 | V8.5.2 and V8.3 reviews | Separate proposed corrections, reviewed causal labels, actions taken and verified results. Version candidate models and train locally only on eligible records. Require deletion, rollback and shadow evaluation. | Blind chronological split by incident, never adjacent windows of the same incident. Compare cold start, baseline-only and feedback variants. Require improved held-out outcomes without worse privacy, abstention or false-alert gates. |

Priorities are memory, online statistics and periodic re-evaluation. Live LLM
fine-tuning is not a prerequisite. A failed challenger leaves the incumbent
available. Freeze the seeds, budgets, metrics and rollback procedure in a
milestone-specific implementation plan before training.

## V8.6 — Independent infrastructure transfer

1. Freeze the investigator, field mappings, software versions and scoring rules.
   Select an independently developed application whose past telemetry was not used
   by the investigator. Start with only its documentation and deployment metadata.
2. Collect real telemetry from isolated services, PostgreSQL, a cache and asynchronous
   workers. A separate fault controller owns the labels, receipts, changes and
   injection times. Pair each failure with a benign or self-clearing lookalike.
3. Measure cold start before any learning, then allow verified learning on a
   separate interval. Run both systems against identical fresh held-out incidents.
   Compare top-one/top-three, abstentions, evidence quality, false alarms, time
   to useful diagnosis, operating cost and outbound data. Report missing instruments.
4. Treat inability to transfer without application-specific code as a result.
   Keep action trials in V9. No automatic promotion or cross-customer training.
