# AiOps after V9.3: what should we improve before V9.4?

15 December 2026 · Research note, not an implementation plan or release decision

Reviewed revision `c86ee46` · [Original brief](competitive_research_architecture_improvement_brief.md) · [Product roadmap](../ROADMAP.md)

**Recommendation: make it possible to tell a team that checkout is failing even when the rest of the application is healthy. Then prove the diagnosis on an application we did not build.** Keep the planned evaluation work in V9.4, but give it this customer-facing problem to measure before expanding the tooling.

The comparison below uses public documentation, a source review and new exploratory checks in isolated workspaces. Resolve AI was not indexed under the product name in Context7; its entries use its own documentation and pricing page directly. Vendor claims indicate available workflows, not performance under our workload. I did not run competitors, interview buyers or establish market share, savings or willingness to pay.

## 1. Where the product currently loses the customer

### A working service can hide a broken operation

I sent synthetic HTTP server spans through the V9.3 console's actual OTLP JSON endpoint. Each trial used a fresh temporary workspace, no background collectors, no model and no historical data. The document specified a **service** error threshold of 5%. Both routes were declared. Each trial had 600 observations.

| Trial | `GET /catalog` | `POST /checkout` | What the console recorded |
|---|---:|---:|---|
| Failures interleaved | 580 successes | 20/20 returned 503 | No incident |
| Same failures together | 580 successes | 20/20 returned 503 | One HTTP 503 incident, then resolved without a successful checkout |
| Healthy control | 580 successes | 20/20 succeeded | No incident |

The service error rate was 3.33%. Its 5% rule was **correctly** below threshold. The coverage problem is that a 100% failure rate on one operation could not be expressed or tracked separately. The second result is especially important: the service recovered by its own criteria, but there was no evidence that checkout recovered. These are failed requests, not necessarily 20 distinct people or lost sales.

**How to reproduce the observation:** OpenAPI 3.0.3, `store` v1, the two operations above, plus `Service store v1` and `Error rate must not exceed 5%.` in Markdown. Send six batches of 100 unique server spans, 10 ms duration, 20 ms apart over 12 seconds, all within the freshness limit, with `http.route`, `http.request.method` and `http.response.status_code`. Checkout is every 30th request in trials 1 and 3; positions 401–420 in trial 2. Other requests return 200. Inspect resolved as well as open cases. No real order was placed. This is a counterexample, not a measured production miss rate.

**Why:** [OTLP normalization](../../ops87/otel.py#L78-L98) retains status, duration and linkage, but not the matched route or HTTP method. In a separate check, changing only the route and span name produced the same normalized envelope digest. [Detection](../../ops86/monitor.py#L375-L443) tracks consecutive observations and active cases by application and service. [Aggregate checks](../../ops84/stream.py#L107-L152) select samples by service. This is not a problem a better language model can fix after ingestion.

### No training dataset does not mean no setup

I also tried a three-operation OpenAPI 3.0.3 document with discovery enabled: `GET /health`, `GET /orders/{id}`, `POST /orders`; 200 and 503 response descriptions.

| Input | Observed result |
|---|---|
| `orders` v1, specification alone | Preview: one service, three routes, zero runnable checks. Registration: 422. |
| Title changed to `Orders API`, no service mapping | Preview: 422. A display title with spaces is not a valid internal service key in this path. |
| Specification, documented timeout and local health URL together | 422. A probe-only registration succeeded separately; sending traces to that registration returned 409. |
| Specification plus `Service orders v1` and `Request timeout: 500 ms` | Registration succeeded. Two fresh 750 ms observations opened one cited service timeout without inference. |
| Document v1 and observed service release v1.4.7 | Rejected as wrong application or release. |

The last check exposes a semantic mismatch. [OpenAPI 3.0.3](https://spec.openapis.org/oas/v3.0.3.html#info-object) distinguishes a document version from an implementation version. [Our importer](../../ops84/extract.py#L84-L89) can turn `info.title` and `info.version` into the service identity. Keep strict isolation; separate document revision, API version and deployed release. Ask for confirmation of a proposed mapping when necessary. A documented 503 response describes a possible response, not an acceptable failure rate.

## 2. What the market changes about the original brief

| Alternative | Verified public capability | Implication for AiOps |
|---|---|---|
| **Datadog Bits + Catalog** | [Investigation](https://docs.datadoghq.com/bits_ai/bits_investigation/investigate_issues/) tests hypotheses and can finish inconclusively. [Catalog](https://docs.datadoghq.com/internal_developer_portal/catalog/troubleshooting/) matches definitions with observed service, method and route. [Guardrails](https://docs.datadoghq.com/bits_ai/bits_remediation/guardrails/) constrain execution. | The wider platform already connects specifications to live traffic. Compete on setup effort and proof of coverage for teams without that stack. |
| **Resolve AI** | [Theories, evidence trails and citations](https://docs.resolve.ai/resolve-overview), [recurring Issues with fix validation](https://docs.resolve.ai/issues), [reinvestigation with updated knowledge](https://docs.resolve.ai/tuning-accuracy). [Custom deployment](https://resolve.ai/pricing) includes a VPC option. | Make unresolved problems persist across alerts. Distinguish a historical reconstruction from a new analysis using later knowledge. Private deployment alone is not unique. |
| **HolmesGPT** | [Scheduled checks](https://holmesgpt.dev/operator/scheduled-health-checks/), [checks triggered by rollouts](https://holmesgpt.dev/0.35.0/operator/triggered-health-checks), [repeatable evaluations](https://holmesgpt.dev/latest/development/evaluations/). | A deployment is an occasion to verify an outcome. Test that a bounded evidence check improves the answer before adding another agent. |
| **Checkly** | [Swagger/OpenAPI import](https://www.checklyhq.com/docs/detect/synthetic-monitoring/api-checks/openapi-spec/) with selectable requests, response assertions and timing limits. | Benchmark the first ten minutes against this experience. Listing operations will not suffice. |
| **Coroot** | [Linux eBPF discovery](https://coroot.com/ebpf), [application inspections](https://docs.coroot.com/inspections/overview) and [release comparisons](https://docs.coroot.com/inspections/deployment-tracking). | Direct competitor for effortless Linux visibility. Test our value where teams cannot grant host-level access, or need business-specific checks. |
| **Netdata** | [Per-agent anomaly detection](https://learn.netdata.cloud/docs/netdata-ai/anomaly-detection) learns locally from incoming metrics. | Not requiring customers to upload a training set is useful but not exclusive. Show which anomalies justify interrupting a human. |
| **OneUptime** | [Self-hosted monitoring and incident management](https://oneuptime.com/docs/en/self-hosted/enterprise), [cited investigations](https://oneuptime.com/docs/en/ai/ai-sre) and [provider choice](https://oneuptime.com/docs/en/ai/llm-provider). | A particularly relevant integrated alternative. Compare time, RAM, maintenance and actual outcomes on the same small deployment. |

**Commercial reality.** [OneUptime](https://oneuptime.com/pricing) offers free open-source self-hosting and lists cloud telemetry at $0.10/GB; its [Compose guide](https://oneuptime.com/docs/en/installation/docker-compose) lists 8 GB RAM for a homelab minimum and 16 GB recommended. [Coroot](https://coroot.com/editions) lists a free community edition and enterprise pricing from $1 per monitored CPU core per month. [Resolve](https://resolve.ai/pricing) publishes usage rates, spend limits and a median $6.90 per page for its Standard Pro model. [Datadog](https://docs.datadoghq.com/account_management/billing/ai_credits/) uses AI credits. These are different units and product scopes, not comparable bills. Do not compare our Python process RSS with another product's full-host recommendation or advertise a savings percentage.

## 3. What to keep and what to improve

The brief's three modes should be **progressive capabilities of one application**, not three products or a setup question about ML.

| Area | Current state in the repository | Highest-value change |
|---|---|---|
| Documentation-first | **Working for supported statements; partial onboarding.** [Local source extraction](../../ops87/onboard.py), [preview and gap display](../../ops86/static/live.js#L559-L618), [registration](../../ops86/server.py#L92-L110). | Save a draft without checks; distinguish discovery from active protection. Allow several scoped sources under one app. |
| Runtime | **Working, partial attribution.** [Local host and probe](../../ops86/agent.py), [source candidates](../../ops92/sources.py), [direct/optional streaming](../v92-telemetry.md). | Preserve operation identity and source class. Add approved release markers, resource limits, OOM/restart evidence and database waits. A host spike cannot identify a service by itself. |
| Detection and prediction | **Rules working; adaptation advisory.** [Reviewed windows](../../ops85/stream.py), [forecast lifecycle](../../ops86/forecasts.py), separate shop/BGL experiments. | Evaluate persistent, workload-aware deviations against simple rules. Track useful lead, coverage and noise by failure family. Do not pool specialist scores into one confidence number. |
| Investigation | **Working, bounded.** [Five specialists](../../ops88/agents.py#L197-L216) run in sequence over case evidence. [Optional model](../../ops86/operations.py#L49-L110) can prioritize approved checks. | Add a limited second pass that collects the *one missing measurement most likely to distinguish the leading explanations*. This is different from parallelizing the existing functions. |
| Memory | **Pieces exist, workflow incomplete.** [Confirmed causes, attempted actions and outcomes](../../ops85/store.py#L67-L141) exist; the [console review](../../ops86/server.py#L333-L347) exposes healthy/reject. [V9.3](../../ops93/history.py) stores factual revisions, not a complete investigation transcript. | Link repeated cases to a reversible problem record. Let operators inspect the confirmation snapshot inline and record independently verified outcomes. Never learn from a model's own conclusion. |
| Prevention | **Review in the console, execution only in a bounded lab.** [Operational decisions](../../ops86/monitor.py#L265-L289) record state. | Separate “proposed”, “approved”, “actually attempted”, “recovered” and “benefit independently verified”. Keep execution disabled. |
| Packaging and delivery | **Local deployment works; shared service not qualified.** One [requirements file](../../requirements.txt) mixes console and research dependencies. [CI](../../.github/workflows/ci.yml) already selects a small subset. | Offer a supported minimal install from the same pins, an offline mode and one redacted notification handoff. Measure full installation cost. Retain one isolated installation per customer pending access controls. |
| Historical ML | **Specialized studies exist; general automated evaluation is planned.** [Existing tracker](../../logml/tracking.py), [seals](../../lab7/evidence.py). | Publish separate scorecards with input seals, denominators, cost and explicit abstentions. Keep schedulers, experiments and model promotion off the decision path. |

### What our evidence actually supports

* [Independent transfer](../thesis-transfer.md): 36/36 sustained disturbances detected and no confirmations on 36 controls, including a distinction between lock waits and similarly slow requests. One instrumented service. This is a good demonstration of what a decisive measurement adds.
* [Adaptive learning](../v85-learning.md): the combined path flagged all 200 eligible incident minutes **and 100/240 normal minutes**. Only 40/200 incident minutes received a correct cause suggestion when abstentions count. This is diagnostic evidence against promoting novelty alone, not a production alert-rate estimate.
* [Full historical replay](../operator-readiness-results.md): 23/78 episodes with evaluable lead, but 23/1,592 overall. Report both. [Warning follow-up](../v914-reliability.md): 21/21 useful ramp proposals, yet 26 false plateau proposals. A quieter notification stream is not necessarily a better predictor.
* [Prevention campaign](../operator-readiness-results.md): 10/10 credited memory preventions, 8/10 storage and no verified queue intervention in the original lab. [Six later pairs](../v914-reliability.md) improved queue results; the original `hold` stands. Do not sell general crash prevention.
* [Storage](../v93-storage.md): 200/200 exact reads on synthetic fixtures. This does not establish that the right diagnostic facts were collected in the first place.

## 4. Recommended order of investment

### First: one application, explicit coverage and recovery

Reuse the existing contract and source adapters. Add a stable application identity, with independently versioned documents, release bindings, operation aliases and approved signal sources. Keep probe, real traffic and synthetic observations distinct even when shown together. A source may be relevant to a service without proving an operation recovered.

Show the operator a **coverage table** with the critical operations first: documented objective, last real sample, probe result, check readiness, blind spot and next safe step. Example:

> **Paiement — 20 échecs sur 20 requêtes observées.** Le catalogue répond. Aucun paiement réussi depuis l’alerte. L’attente du pool n’est pas mesurée ; impossible de distinguer saturation et verrou SQL. Prochaine vérification : relever le temps d’acquisition et l’attente de verrou.

This is an illustrative target, not current output. Map a known method and [route template](https://opentelemetry.io/docs/specs/semconv/http/http-spans/) to a bounded identifier locally. Never retain raw paths or query strings as dimensions. Keep an explicit unassigned bucket. A unique operation must remain identifiable through direct delivery, Kafka, replay and review; version the new envelope and keep the sealed V9.2/V9.3 sources reproducible.

Do not automatically execute imported URLs or business operations. Offer an explicitly selected, approved read-only health check. Show sparse evidence as **insufficient**, not healthy. Keep service checks alongside operation checks; use separate confirmation and recovery windows. Group related symptoms into one notification without discarding the underlying cases. Evaluate [multi-window SLO alerting and low-traffic alternatives](https://sre.google/workbook/alerting-on-slos/) only when the budget and denominator are meaningful.

### Next: give V9.4 an evaluation question

**Can a developer connect an unfamiliar application and correctly identify its first affected operation faster, without more false alarms?** Start with the current release as the baseline. Proposed pilot gates below are targets, not results:

1. Recruit five developers with different unfamiliar services. Include sparse docs, an API with a database, mixed traffic and a multi-service deployment. Start from an empty workspace with no uploaded dataset or provider key. Record installation separately from configuration time. Require at least four of five to reach a verified check in ten minutes after install, without developer assistance or code written for the customer. Record all failures.
2. Independently inject interleaved and clustered checkout errors, slow SQL with and without locks, benign traffic shifts, a normal deployment, lost telemetry and a return to health on the wrong route. **Pass only if both checkout outages are surfaced and neither is cleared by unrelated traffic.** No cross-application evidence, unsupported customer counts, hidden failures or unauthorized actions.
3. Compare rules alone, rules plus reviewed baselines, then optional model assistance on the same evidence cutoff. Measure affected-operation recall, false interruptions per service-day, investigation accuracy on answerable cases, justified abstention on unanswerable ones, citation validity, time to the first correct next check, operator effort and cost. Use a longer shadow period for noise; five demos cannot estimate field reliability.
4. Add a read-only local scorecard before scheduling jobs. Store the difference between **what was known then** and **what a later investigation learned**. Re-run closed cases against a challenger without feeding future facts to the original decision. Use [OpenRCA](https://iclr.cc/virtual/2025/poster/32093) for an external diagnosis challenge where fields map, and [AIOpsLab](https://proceedings.mlsys.org/paper_files/paper/2025/hash/d1f9e4a9f109b6e8b75ed362736f22ec-Abstract-Conference.html) for evaluation design. Neither substitutes for onboarding or prevention trials.

### Then: investigate, remember and verify

Try a bounded investigator with one additional evidence request and a deadline. For a slow checkout, compare connection acquisition delay, SQL lock wait and a linked downstream span. Preserve contradictory evidence. A deployment near the onset is a clue, not a cause. Compare the extra check with the existing five specialists on matched incidents before considering more agents. Use local rules by default and measure incremental benefit per model call.

Connect related cases only within a compatible scope. Record who confirmed a cause, why, what was attempted, whether the target operation recovered, and whether recurrence was observed under comparable traffic. Permit unlinking and correction. A new release with no traffic is **awaiting verification**, not a successful fix.

## 5. First market to test

**Hypothesis:** a small French-speaking SaaS or e-commerce team in Morocco, operating a few APIs and a database without a dedicated reliability engineer, is a better first pilot than a large regulated enterprise. An agency can introduce a single consenting customer with a dedicated workspace. Shared multi-customer access is a later product.

Local alternatives already exist: [Nindohost](https://nindohost.ma/infogerance/) offers managed servers and [AXONE](https://axone-sys.com/observability.html) offers observability and managed supervision. Both illustrate substitutes and possible partners, not evidence of unmet demand. [CNDP](https://cndp.ma/transfert-de-donnees-a-letranger) describes conditions for transferring personal data abroad; local storage by itself proves neither compliance nor that all data must remain in Morocco.

Interview ten teams about their **last** incident: Who noticed first? What looked healthy? What evidence settled it? How long did that take? What access was forbidden? What did support and tools cost? Ask to observe setup against their existing solution. Test a fixed price per monitored application with included limits against a paid setup/support option, using real pilot commitments rather than hypothetical enthusiasm. Measure customer effort, compute, storage, model spend and support time before pricing geographically. Defer broader geographic expansion until a repeatable buyer and problem emerge.

**Positioning to test:** “Start with your API description and one approved signal. See which customer operations are covered, what failed, what evidence is missing, and whether the same operation recovered.” The strongest proof is a blind mixed-traffic demonstration, not a list of agents.
