# AiOps production roadmap

| Branch | Purpose |
|---|---|
| [`production-vision`](https://github.com/Hamza-Lakehayli/AiOps/tree/production-vision) | Future product development. Base production work here and target this branch for integration. |
| [`main`](https://github.com/Hamza-Lakehayli/AiOps/tree/main) | PFA presentation and report. The shared starting point is [V9.3 at `c86ee46`](https://github.com/Hamza-Lakehayli/AiOps/commit/c86ee463dabfe264ea4502d14419727b5638ed66). |
| [`PFA`](https://github.com/Hamza-Lakehayli/AiOps/tree/PFA) | Preserved [V6 academic snapshot](https://github.com/Hamza-Lakehayli/AiOps/commit/071a43e72de80807432429b3fa2c4a0af50f301e) and original evidence. |

**Product goal:** a company starts with documentation, connects current telemetry and gets a cited investigation without uploading a historical log dataset, labeling past incidents or training a customer-specific model. Answer four questions: what happened to customers, where did it originate, why do we think so, and what should we verify next? Configuration, deployment manifests, traces and verified incident history can improve the answer; none is a prerequisite for importing documentation. Intervene only when a measured response improves customer outcomes.

**Operator entry point:** [Live console on port 8790](live-monitoring.md). Run `python -m ops86.server` for local host and application monitoring. Connect a loopback HTTP route or supply documentation and a current stream. The optional `--shop` bridge exposes authenticated V7 observations and investigations. See the [operator guide](v91-operator.md).

**Current: [V9.6.1 Keycloak authentication](v961-keycloak.md).** Local operator and viewer roles with scoped telemetry clients. The [five-developer usability target](v933-coverage.md#essai-utilisateur) remains unmeasured. The [original prevention campaign](operator-readiness-results.md) remains on hold. Production interventions are disabled.

**Next: pilot prerequisites.** Independent installation review, field onboarding, access control and shared-state recovery must precede any V10 customer deployment. See the [original brief](research/competitive_research_architecture_improvement_brief.md) and [market findings](research/v93-market-findings.md).

## Production priorities

**Promise to test:** connect an unfamiliar application with its API description and one approved signal. Show which operations are covered, what failed, what evidence is missing and whether **the same operation** recovered. An operator should get a useful answer without supplying training data, installing a separate observability platform or configuring an AI provider.

**Why this order:** in an [exploratory V9.3 test](research/v93-market-findings.md#1-where-the-product-currently-loses-the-customer), 580 catalog requests succeeded and all 20 checkout requests failed. The service-wide 3.33% error rate was below its 5% threshold. Interleaved failures opened no case. Grouped failures opened a case that catalog successes then closed. The service-level result cannot establish checkout recovery. This is a synthetic counterexample, not a field failure rate.

### P0 · Make the first application useful

1. **One application profile.** Accept partial documentation, a local health probe and approved telemetry together. Distinguish display names, stable service IDs, document versions, API versions and deployed releases. Save incomplete profiles as drafts. Reconcile declared and observed dependencies without treating a startup dependency as proof of a request. Never run an imported URL or business operation automatically.
2. **Operation-specific evidence.** Bind method and matched route template to a bounded local alias within application, contract, service and release. Keep unknown routes unassigned. Preserve the alias across direct delivery, Kafka, history and isolated replay. Keep raw paths, query strings and customer identifiers out of labels and provider prompts. Maintain separate evidence for probes, synthetic tests and real requests.
3. **Coverage in the French console.** Show critical operations first, with documented objective, latest observation, sample count, probe result, active checks, gaps and next safe check. Distinguish missing evidence from healthy traffic. Group related notifications without deleting individual cases.

**Acceptance scenario:** detect both checkout failure patterns and leave the healthy control clear. Catalog traffic, a green health probe, missing data and a new deployment must never establish checkout recovery. Verify recovery with fresh successful checkout observations under the applicable rule. Report failed requests separately from distinct customers or lost sales.

### P1 · Improve decisions and verify outcomes

* **Evaluation before automation.** Compare rules alone, reviewed baselines and optional inference with the same evidence cutoff. Count false interruptions per service-day, affected-operation recall, useful lead, time to the first correct next check, justified abstentions, citation accuracy and total investigation cost. Keep synthetic, replay and live results separate.
* **Active investigation.** Let the existing coordinator request one additional approved read-only measurement within a time and cost budget. Test whether it distinguishes competing explanations, such as acquisition delay versus a SQL lock. Record contradictory evidence and abstain when the measurement is unavailable.
* **Verified operational memory.** Link recurring incidents reversibly within compatible scopes. Preserve what was known at confirmation separately from later corrections. Record the proposed cause, confirmed cause, approval, actual attempt, observed recovery and independently verified benefit as distinct facts. Track recurrence under comparable traffic after a fix.
* **Prediction and prevention.** Compare workload-aware baselines, change-point detection and resource exhaustion forecasts against simple rules. Evaluate benign drift, sparse traffic and sudden failures separately. Keep proposals advisory; require independent action-specific trials, explicit permissions, timeout, rollback and post-checks before considering any change to execution authority.

### P2 · Validate deployment and demand

Start customer discovery with small French-speaking SaaS and e-commerce teams in Morocco. Interview ten teams about their last incident, existing tools, cost, missing evidence and access constraints. Observe setup against their current workflow. Test a fixed application price versus paid setup and support through pilot commitments. Treat geography, pricing and demand as hypotheses.

Build toward a minimal self-hosted install from the existing root dependency pins, with an offline path and one redacted notification channel. Measure installation time, CPU, memory, disk, inference spend and support effort. Use a separate workspace per customer until access controls and shared-state isolation are independently qualified. Defer broader expansion and custom model training until evidence justifies them.

## Onboarding contract: zero history

The product must distinguish documented expectations from live observations, learned baselines and verified outcomes. Documentation alone can describe a system and propose checks. It cannot establish that a failure is happening. Missing evidence must be explicit. The BGL dataset, historical shop studies, learned predictors and hosted model keys are optional research or advisory resources, never startup requirements.

| Maturity | What the operator gets | Minimum evidence |
|---|---|---|
| 0 · Documented | Cited application inventory, dependencies, limits, objectives and instrumentation gaps | Local documentation; optional deployment configuration |
| 1 · Cold start | Current breaches, ranked immediate explanations and unknowns | Fresh telemetry linked to the documented application and version |
| 2 · Behavioural | Novelty signals and adaptive baselines | Sufficient verified healthy windows by version and traffic regime |
| 3 · Experience | Similar cases with a distinction between suspected cause, confirmed cause and verified remedy | Reviewed outcomes and corrections |
| 4 · Predictive | Validated application-specific forecasts | Diverse chronological holdouts with enough incidents and exposure |
| 5 · Qualified response | Bounded intervention, verification and rollback | Independent action-specific benefit and safety evidence |

Maturity follows evidence, not days since installation. The zero-history path must work fully locally, with no network model calls, cloud export, or customer data shared across scopes. Keep explicit optional hosted and customer-managed inference separate from this path. Synthetic cases may exercise extraction, generate test scenarios and identify instrumentation gaps; they are neither healthy training history nor evidence of field accuracy. Preserve NVIDIA, Ollama and offline investigation options in V8.3.

**Transfer acceptance test:** start on an unseen application with an empty workspace. Import only its documentation, optionally deployment metadata, then connect new events. Inject faults and benign controls without passing the schedule, labels or future events to the agent. Score the very first incident, time to useful diagnosis, citation fidelity, unknowns, false alarms and coverage. After learning from verified local observations, repeat on fresh incidents against the frozen cold-start version. Require a separately developed application and real infrastructure before claiming transfer. [Learning and transfer plans](plans/v85-learning-and-v86-transfer.md).

## The investigation every release must support

Use a slow checkout as the end-to-end acceptance scenario. These are **target behaviours**, not results from the shop.

1. **Quantify impact.** Establish the affected journey, time range, failed/slow requests, baseline and missing observations. Preserve the exact evidence available at confirmation.
2. **Follow the request.** Correlate parent/child spans on the same trace. Locate the slow hop and compare its dependencies to the versioned service graph. Distinguish a customer-facing symptom from a downstream bottleneck.
3. **Check competing explanations.** Use scoped, read-only tools to inspect service and host metrics, logs, database waits and connection use, recent changes and the affected version's technical documentation. Look for evidence against each explanation, including benign spikes.
4. **Consult memory.** Retrieve reviewed, compatible previous incidents and runbooks. Separate a prior observation, an attempted remedy and a verified outcome. Never let a future document or a different customer's record explain an earlier incident.
5. **Rank causes and abstain.** If payment latency dominates and independent evidence shows 50/50 connections occupied and high acquisition waits, report pool exhaustion as a possible immediate cause. A recent deployment alone cannot prove a connection leak. Show what would distinguish a leak from a traffic surge. If waits are unmeasured, say so. The current shop's `pool_usage` measures active HTTP requests, not database connections.
6. **Deliver a cited report.** Include customer impact, incident timeline, affected path, ranked hypotheses, evidence for and against, uncertainty, next diagnostic checks, and operator corrections. Each factual assertion must resolve to an observation or approved passage. Any response proposal is evaluated separately from diagnosis.

Test this workflow on matched injected faults and benign controls with hidden labels, then on a second independently built application. V8 investigation targets: ≥85% top-one and ≥95% top-three accuracy on independently attributable incidents, <2% unsupported claims, 100% valid citations, P95 <30 s including collection and inference, zero cross-scope disclosures and zero unauthorized actions. Report unanswerable cases, abstention and coverage separately. Measure local and hosted inference on identical evidence. A citation match alone is not diagnosis accuracy.

Release names describe scope, not dates or permission to deploy. Each milestone ends with a written decision, even when a proposed capability fails its gate.

**Current operational decision — V9: `review_only`.** The [temporary FIFO reserve](v9-prevention.md) met its simulated gates, but the simpler feedback policy had fewer late jobs in every regime. Execution remains confined to the disposable lab. The earlier [V7.5.4 study](v754-results.md) remains `hold`; its best staged recovery gain was 24.45% against a 30% target. Neither result authorizes actions on a customer system.

**Investigation track:** [V8.4](v84-zero-history.md) supplies documented checks without prior application data. [V8.7](v87-generalization.md) and [V8.8](v88-investigation.md) distinguished measured lock waits from similar slowdowns in a controlled lab. [Learned deviations](v85-learning.md) remain advisory. The next test is whether reusable collectors preserve that evidence on an independently instrumented service. A successful probe alone cannot establish customer impact.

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
| **V8.1 · scoped knowledge and incident memory** | Retrieve version-compatible checks and reviewed recoveries at a known cutoff. | Read-only assistance. [Plan](plans/v81-knowledge.md) · [Results](v81-knowledge.md) · [Evidence](evidence/v81-knowledge01.json). |
| **V8.1.1 · application documentation** | Import technical documentation, search actual passages, and open a versioned source citation. | Lab implementation available. [Plan](plans/v811-documents.md) · [Operating guide](v812-context.md). |
| **V8.1.2 · application topology** | Follow declared and observed dependencies, explain missing edges and identify potentially affected callers. | Validated on shop replay and isolated graph fixtures. [Plan](plans/v812-topology.md) · [Evidence](evidence/v812-context01.json). |
| **V8.2 · root cause investigation** | Ask bounded diagnostic questions, rank alternatives and separate the immediate failure from an underlying cause. | Lab study complete, advisory only. [Plan](plans/v82-investigation.md) · [Results](v82-investigation.md) · [Evidence](evidence/v82-diagnosis01.json). |
| **V8.3 · operator experience** | Inspect the path and citations, ask follow-ups and correct the investigation. | Local workspace available. [Plan](plans/v83-dashboard.md) · [Usage and validation](v83-dashboard.md). Measure operator outcomes separately. |
| **V8.4 · documentation-first onboarding** | Start from an empty local workspace without historical telemetry. | Local pilot. [Plan](plans/v84-zero-history.md) · [Results](v84-zero-history.md) · [Evidence](evidence/v84-cold01.json). |
| **V8.4.1 · knowledge extraction** | Infer a versioned application model from documentation and optional configuration. | Source locations, conflict detection, missing information and operator inspection. |
| **V8.4.2 · monitoring generation** | Derive checks and telemetry requirements from documented objectives. | Reject ambiguous units and thresholds. No invented baselines or executable document content. |
| **V8.4.3 · cold-start investigation** | Diagnose fresh logs and measurements using the documented model. | Separate observations, hypotheses, counter-evidence and missing context. Test withheld failures and lookalikes. |
| **V8.5 · continuous local learning** | Improve after onboarding while retaining the cold-start fallback. | Experiment complete; promotion withheld. [Plan](plans/v85-continuous-learning.md) · [Results](v85-learning.md) · [Evidence](evidence/v85-learning01.json). |
| **V8.5.1 · patterns** | Discover log templates and unusual sequences locally. | Test novelty, redaction, drift, bounded memory and event-order gaps. |
| **V8.5.2 · adaptive baselines** | Learn normal ranges by version, traffic and season. | Quarantine incidents, maintenance and uncertain windows; detect baseline contamination. |
| **V8.5.3 · verified feedback** | Learn from confirmed causes and checked outcomes. | Evaluate challengers in shadow mode; retain rollback and export/deletion controls. |
| **V8.6 · infrastructure and independent transfer** | Localize real service degradation outside the shop simulator. | Initial trial complete; causal transfer unqualified. [Plan](plans/v86-transfer.md) · [Results](v86-transfer.md) · [Evidence](evidence/v86-transfer01.json). |
| **V8.6.1–6 · unified live product** | Open one workspace for real infrastructure, application traffic, logs, incidents, predictions, investigation and learning. | Local pilot available. [Plan](plans/v86-live-product.md) · [Operating guide and validation](live-monitoring.md) · [Screenshot](evidence/v866-live.png). |
| **V8.7 · autonomous onboarding and diagnostic generalization** | Reduce per-application integration, discover topology and distinguish benign changes from incidents. | Local pilot; persistent benign drift unresolved. [Plan](plans/v87-generalization.md) · [Results](v87-generalization.md) · [Evidence](evidence/v87-generalize02.json). |
| **V8.7.1 · evidence conversation** | Answer operator questions with case-specific evidence, recovery criteria and optional model-composed checks. | [Plan and privacy boundaries](plans/v871-evidence-chat.md). |
| **V8.7.2 · automatic operations** | Investigate and rank automatically, retain forecast outcomes and ask humans to review prevention proposals. | [Implementation plan](plans/v872-automatic-operations.md). Decisions are advisory only. |
| **V8.8 · autonomous investigation** | Coordinate evidence specialists, compare competing causes, retain incident-specific conversation and generate grounded checks. | Local pilot. [Plan](plans/v88-autonomous-investigation.md) · [Operating guide](v88-investigation.md) · [V8.7 replay](evidence/v88-generalize02-replay.json). |
| **V9 · adaptive prevention** | Decide whether, when and for how long to intervene. See verification, cost and rollback in one timeline. | [Frozen protocol](plans/v9-adaptive-prevention.md) · [Results](v9-prevention.md) · [Audit](evidence/v9-audit.json). `review_only` for temporary FIFO capacity. Human-approved execution in the disposable sandbox only. |
| **V9.1 · operator experience** | Organize the console around decisions, evidence and actual agent activity. | Local pilot. [Plan](plans/v91-operator-experience.md) · [Workflows and validation](v91-operator.md). |
| **V9.1.1 · impact questions** | Distinguish failed probes, possible user impact and the customer evidence needed for confirmation. | [Plan](plans/v911-impact.md) · [Operator guide](v91-operator.md). |
| **V9.1.2 · incidents and model comparisons** | Follow an incident through recovery in one expandable row and compare forecasts by source, horizon and unit. | [Plan](plans/v912-incident-predictions.md) · [Operator guide](v91-operator.md). |
| **V9.1.3 · explanation provenance** | Distinguish observed measurements, documented procedures, local policies and generated advice in each incident. | [Plan](plans/v913-guidance.md) · [Operator guide](v91-operator.md). |
| **V9.1.4 · prevention reliability** | Detect sustained violations of either queue limit, assess temporary capacity, reconcile completions and group repeated warnings. | [Plan](plans/v914-prevention-reliability.md) · [Follow-up](plans/v914-warning-followup.md) · [Results](v914-reliability.md). |
| **V9.2 · unified telemetry and streaming** | Connect OpenTelemetry Collector, Prometheus, logs and approved infrastructure sources through one contract. Direct by default; Kafka optional. | Local `review_only`. [Guide](v92-telemetry.md) · [CI](ci.md) · [Protocol](plans/v92-transport-study.md) · [Evidence](evidence/v92-transport01.json). |
| **V9.3 · storage and replay** | Retrieve scoped incident facts beyond the live window. Compare SQLite, PostgreSQL, Loki, Tempo and Jaeger. | Local history available. Migration `hold`: 200/200 exact reads, no local latency advantage from switching metadata or logs; secondary index recovery unqualified. [Plan](plans/v93-storage.md) · [Guide](v93-storage.md) · [Evidence](evidence/v93-storage01.json). |
| **V9.3.1 · unified application profile** | Combine documentation, health checks and current signals in one scoped profile. | Local pilot. [Plan](plans/v931-onboarding.md) · [Guide and checks](v931-onboarding.md). |
| **V9.3.2 · operation-aware detection and recovery** | Track service and operation symptoms independently. | Local pilot. [Plan](plans/v932-operations.md) · [Mixed traffic and replay checks](v932-operations.md). |
| **V9.3.3 · coverage and failure simulation** | Show protection gaps and validate them in disposable application-specific scenarios. | Local pilot. [Plan](plans/v933-coverage.md) · [Guide and pending usability study](v933-coverage.md). Target four of five unfamiliar developers reaching a verified check within ten minutes after installation, unaided. |
| **V9.4 · automated MLOps** | Publish separate evaluation scorecards for detection, prediction, diagnosis and prevention. | Offline tracking only. [Plan](plans/v94-mlops.md) · [Guide](v94-mlops.md) · [27 scorecards](evidence/v94-scorecards01.json). No automatic model promotion. |
| **V9.5 · active investigation and verified memory** | Check one late child span, retain operator-confirmed outcomes and revisit compatible cases. | Local, read-only SQL pilot. [Plan](plans/v95-investigation.md) · [Results](v95-investigation.md) · [Evidence](evidence/v95-investigation01.json). No demonstrated benefit from graph orchestration. |
| **V9.5.1 · predictive intelligence and governed prevention** | Compare advance warnings and bounded reserve policies on fresh synthetic workloads. | `hold`. [Protocol](plans/v951-prediction.md) · [Results](v951-prediction.md) · [Evidence](evidence/v951-forecast01.json). No new action qualified. |
| **V9.5.2 · joint queue intelligence** | Distinguish demand surges from throughput loss and estimate usable lead. | Read-only. [Plan](plans/v952-intelligence.md) · [Results](v952-intelligence.md) · [Evidence](evidence/v952-queueintel01.json). Intervention `hold`. |
| **V9.6 · CI/CD and deployment readiness** | Isolated integration tests, Docker Compose packaging and release verification. | [Plan](plans/v96-delivery.md) · [Local candidate and rollback](v96-delivery.md). Independent review pending. |
| **V9.6.1 · Keycloak** | Sign in and separate workspace read, operator and application ingestion permissions. | [Plan](plans/v961-keycloak.md) · [Local guide](v961-keycloak.md). Single workspace; remote TLS and independent access review pending. |
| **V10 · company pilot and deployment** | Onboard one external team with agreed reliability, access and operating costs. Evaluate kind, Kubernetes and Terraform for the target environment. | Planned. Named service owner, approved data boundaries, authenticated encrypted transport, independent audit, least privilege, disaster recovery and capacity tests. At least 30 days of read-only shadow operation and sufficient local incident evidence before a separate change review. |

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

**V9 evidence follow-up.** `reserve01` met the frozen simulated criteria, but always using feedback release produced fewer late jobs in every regime. A fresh holdout must compare against this simpler policy and explicitly price unnecessary starts, human approval latency and false interventions. The next qualification needs independently operated queue workloads and live post-checks. A grant in the disposable lab cannot authorize a customer service.

**V9.2–V9.6 — one product, two delivery modes.** Keep direct HTTP/JSONL and scoped OTLP JSON for local use. For larger installations, offer a durable relay and optional Kafka after validation and masking. Both paths use the same evidence, detection and decision rules and French console. Historical replay cannot update live incidents, healthy baselines or approvals. Keep training and experiment tracking off the live path. See the [technology decisions and adoption criteria](plans/v92-platform.md#technology-decisions).

**V10 — operate with a customer.** Agree on service objectives and the cost of missed incidents versus interruptions. Test identity separation, retention, secrets rotation, failover, backup restoration, operating cost and load capacity. Integrate one application through the qualified V9.2 contract; the [V7 contract](v7-integration.md) remains the shop reference. Require reproducible evidence and a staffed escalation route before expanding targets.

## Release discipline

- Preserve each baseline, input split, source version, threshold and decision. Use fresh study IDs for changed experiments. Never retune on the final test.
- Track drift, false alarms, operator feedback and incident outcomes per service and version. Retraining creates a challenger, never an automatic replacement. Keep an independently tested rollback path.
- Record software readiness and scientific qualification separately. A failed gate creates a specific follow-up with a new holdout. It never becomes a waiver.
- Publish a Markdown plan before implementation and a results note afterward. Keep raw telemetry, credentials, mutable stores, private schedules and unreviewed artifacts out of Git.
- Base future production milestone branches on `production-vision` and merge reviewed changes back there. Require Windows and Linux CI before integration. Keep the PFA presentation independent of the production backlog.
