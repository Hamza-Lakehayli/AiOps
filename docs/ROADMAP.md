# AiOps product roadmap

**Product goal:** help a service team detect customer harm, understand its cause and intervene only when a measured response improves customer outcomes. The first journey is checkout → payment → accepted order → fulfilment. The second client, a report renderer, tests whether collection is independent of the shop.

`main` is the product line. [`PFA`](https://github.com/Hamza-Lakehayli/AiOps/tree/PFA) preserves the academic V6 snapshot. Release names describe scope, not dates or permission to deploy. Each milestone ends with a written decision, even when a proposed capability fails its gate.

**Current decision — V7.5.4: hold, shadow only.** In the [paired study](v754-results.md), non-useful short warnings fell from 307 to 56 across 4,800 observations, with five additional misses under impaired shocks. All four regimes met the initial short-warning targets. The best staged recovery gain was 24.45% against a 30% target; the predictive policy had one extra episode. Impaired gateway recall and live support remain insufficient. Automatic intervention stays disabled.

**V8.0 — investigation foundation available.** [Plan](plans/v8-investigation.md) · [Operator guide and fallback check](v8-investigation.md). The local CLI reconstructs the original checkout incident with evidence references, gaps and contradictions. Optional assistance tries Ollama first, then NVIDIA only on timeout. Three archived incidents verified citation selection; independent diagnosis accuracy is still unmeasured. Next: V8.1 scoped knowledge and retrieval.

## Release sequence

| Milestone | Operator outcome | Evidence required to advance |
|---|---|---|
| **V7 · reference platform** | Follow a live order across services, acknowledge an incident, inspect evidence, refuse unsafe actions and recover from a disconnect. | Verified lab handoff: 5,400/5,400 business signals reconciled, 4.79 s catch-up after a 60 s disconnect. [Specification](../SPEC-v7.md) · [Operations](v7-operations.md) · [Release record](evidence/v7-pilot02.json). |
| **V7.5 · detection and prediction reliability** | See when evidence is missing, retain useful monitoring under partial loss and get earlier, lower-noise warnings. | Beat frozen V7 on matched unseen workloads, quantify alert cost, verify online/offline parity and withhold authority on weak evidence. [Plan](plans/v75-reliability.md) · [Evidence and commands](v75-results.md). |
| **V7.5.1 · alert quality and validation** | Separate advisories, first confirmations, sustained escalation and visibility gaps. | Engineering study completed; promotion withheld. [Plan](plans/v751-alert-quality.md) · [Results and ablation](v751-results.md) · [Aggregate evidence](evidence/v751-quality01.json). |
| **V7.5.2 · adaptive alerting and short-horizon prediction** | Distinguish an incident update from an interruption, track near and imminent risk, and measure recovery separately. | Engineering study complete, promotion withheld. [Protocol](plans/v752-adaptive-alerting.md) · [Results](v752-results.md) · [Aggregate evidence](evidence/v752-adaptive01.json). |
| **V7.5.3 · resilient detection and recovery optimization** | Recheck uncertain incidents using independent progress observations. Compare warning lead and bounded recovery costs. | Engineering study complete, promotion withheld. [Plan](plans/v753-resilience.md) · [Results](v753-results.md) · [Aggregate evidence](evidence/v753-resilient01.json). |
| **V7.5.4 · confidence and stable recovery** | Separate transient pressure from sustained risk, compare staged release at a fixed capacity budget. | Study complete, promotion withheld. [Plan](plans/v754-confidence.md) · [Results](v754-results.md) · [Aggregate evidence](evidence/v754-stable01.json). |
| **V8 · investigation and knowledge** | Understand the most plausible causes, contradictory evidence and a reviewed response for this service version. | Build a scoped, versioned library of resolved incidents and runbooks. Compare retrieval alone, deterministic ranking and grounded local summaries. Reject unsupported citations and cross-scope retrieval. Preserve detection during advisor outages. |
| **V8.1 · scoped knowledge and incident memory** | Retrieve version-compatible checks and reviewed recoveries at a known cutoff. | [Implementation plan](plans/v81-knowledge.md). Validate retrieval independently from root-cause diagnosis. |
| **V9 · adaptive prevention** | Decide whether, when and for how long to intervene. See verification, cost and rollback in one timeline. | Qualify each action separately on fresh paired workloads. Demonstrate lower customer harm than passive and simpler controls. A failed study leaves execution disabled. |
| **V10 · company pilot and deployment** | Onboard one external team with agreed reliability, access and operating costs. | Named service owner, approved data boundaries, authenticated encrypted transport, independent audit, least privilege, disaster recovery and capacity tests. At least 30 days of read-only shadow operation and sufficient local incident evidence before a separate change review. |

### Starting evidence

V7's selected boosting model warned in time for 81/192 main and 64/192 shifted delay episodes, with precision 98.78% and 100%. V7's stressed windows provided no eligible decisions. Strict confirmation rules detected checkout issues, but shifted fulfilment notifications were noisy. The first real-time pilot also found a pre-admission telemetry omission even though every accepted event was projected. Keep **source completeness**, **transport integrity**, **detection** and **prevention** as separate measurements.

## Business scorecard

These are engineering goals, not measured service guarantees. Check every family and traffic regime separately. Unknown is never healthy. An alarm is useful only once per episode. Measure lead at actual publication, not the timestamp of the underlying observation.

| Measure | V7.5 gate | Longer-term objective |
|---|---:|---:|
| Confirmed incident recall | ≥90% | ≥95% |
| Early fulfilment warning recall, all episodes | ≥65% | ≥85% |
| Useful notification precision | ≥85% | ≥90% |
| Non-useful notifications per monitored service-day | <1 | <0.5 |
| Detection recall during partial telemetry loss | ≥60% | ≥80% |
| P95 from independent confirmation to published detection | <5 s on representative live data | <2 s |
| Useful early lead | 300–600 s | Service-specific, long enough for the intervention |
| Net early prevention | Not an action trial | Positive lower 95% bound, work toward ≥50% of avoidable workloads |
| Restricted recovery time reduction | Not an action trial | ≥30%, then ≥50% |
| Lost orders, duplicate charges, unauthorized actions | 0 | 0 |

Report denominators, supported exposure, censored outcomes, coverage, uncertainty and false alerts alongside percentages. One clean demonstration cannot qualify a family. Do not dilute missing evidence by pooling unrelated services. A new candidate progresses from offline comparison to read-only shadow, independent review and finally limited lab execution. Production permission is a separate decision.

## How the product evolves

**V7.5 — evidence before complexity.** Combine service rules, robust statistics, causal queue trends, anomaly diagnostics and supervised forecasts. Test benign lookalikes, unseen load shapes, loss, delay, duplication and blackouts. Monitor distribution shifts and keep the incumbent available. A forecast can be useful without authorizing any action.

**V8 — investigation with provenance.** Separate detection, correlation, investigation, prediction, hypothesis ranking, response planning, verification and knowledge curation. Use deterministic code where freshness and consistency matter. Retrieve only approved service-scoped records valid at decision time. Record provenance, abstention, retrieval quality, time to diagnosis and operator corrections. No free-form tool access.

**V9 — learn which actions help.** Start with the existing standby queue. A 300 s lease started after 30 s may expire before a 5–10 minute forecast matures. Compare delayed start, fixed duration and feedback release against reactive and passive controls. Expand the isolated fault lab to memory growth, CPU saturation, database pressure, network degradation, disk exhaustion, dependency failures, bad releases, retry storms and cascades. Pair every fault with benign and spontaneous-recovery cases. Add traffic redistribution, circuit breakers, controlled replacement and rollback only with an owner, budget, bounded scope, expiry, independent post-check and tested stop.

**V10 — operate with a customer.** Agree on service objectives and the cost of missed incidents versus interruptions. Test identity separation, retention, secrets rotation, failover, backup restoration, operating cost and load capacity. Integrate one application through [the telemetry contract](v7-integration.md). Require reproducible evidence and a staffed escalation route before expanding targets.

## Release discipline

- Preserve each baseline, input split, source version, threshold and decision. Use fresh study IDs for changed experiments. Never retune on the final test.
- Track drift, false alarms, operator feedback and incident outcomes per service and version. Retraining creates a challenger, never an automatic replacement. Keep an independently tested rollback path.
- Record software readiness and scientific qualification separately. A failed gate creates a specific follow-up with a new holdout. It never becomes a waiver.
- Publish a Markdown plan before implementation and a results note afterward. Keep raw telemetry, credentials, mutable stores, private schedules and unreviewed artifacts out of Git.
