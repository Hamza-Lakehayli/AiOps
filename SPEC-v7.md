# V7 product specification — Incident detection and controlled prevention

**Status:** proposed engineering baseline · 13 December 2026 · **First customer:** the team operating checkout and order fulfilment.  
**Delivery model:** a reusable operations platform, validated first against a separate, working e-commerce application. [Implementation plan](docs/plans/v7-incident-platform.md) · [V6 evidence](artifacts/v6/index.md).

## 1. Product decision

An on-call engineer should be able to answer four questions from one incident:

1. **Who is affected?** Which service, customer journey, transactions and service objective are at risk?
2. **What changed?** Which measurements support the diagnosis, what contradicts it, and how fresh are they?
3. **What can we safely do now?** Which response is permitted, what does it cost, and when will it stop?
4. **Did it help?** Did customers receive better service, or did the alarm merely disappear?

Start with one preventable failure: **accepted orders waiting too long for fulfilment because processing capacity falls behind demand**. Also detect checkout failures and dependency latency, for which V7 may investigate and escalate but cannot automatically intervene. Keep a useful monitoring product even if prediction or intervention never qualifies.

The shop is the first client of the platform. A second, independently authored application must be able to send telemetry through the same public contract, without importing shop code, revealing its database or adopting its incident thresholds. V7 is a single-organization engineering pilot. External integrations start read-only. Production authority requires a separate release decision.

### Why change direction now?

| V6 observation | V7 design consequence |
|---|---|
| The BGL rule anticipated 24 of 80 covered episodes, but only 24 of 1,435 overall on the new locations. | Instrument the service itself. Measure the share of incidents with usable early evidence before investing in more classifiers. |
| All 33 responses expired in the accelerated Qwen replay. Direct decisions were valid on 24/24 validation windows but warned on four of five case-control negatives. | Fast decisions are independent of language inference. Measure correctness, latency and usefulness separately. |
| The selected worker detector generated 1.067 non-useful alerts per day on double peaks, above the limit of one. All five strategies remained inactive on 480 workloads. | Keep that refusal. Qualify a **new** detector on the new target, then independently evaluate a bounded response. Zero actions are evidence of enforcement, not efficacy. |

## 2. Users, scope and release stages

| User | Job to be done | Authority in this release |
|---|---|---|
| Service owner | Register a source, route, dependency graph, owner and service objective | Versioned configuration reviewed before startup; no browser-supplied execution targets |
| On-call operator | Prioritize, acknowledge, assign, investigate, request or stop a response | Only assigned services and environments |
| Approver | Review current evidence, costs and conflicts; approve or reject a request | Separate identity; cannot approve their own request |
| Viewer / auditor | Inspect incidents, evidence, changes, decisions and post-checks | Read-only, scoped, redacted export |
| Platform administrator | Provision identities, disable actions and recover the platform | Cannot bypass qualification, authorize arbitrary commands or silently edit history |

| Stage | What is available | Exit decision |
|---|---|---|
| **V7.1 — Observe** | Working shop, second integration, continuous data collection, operator incident queue and independent service measurements | Prove event integrity, correct isolation, useful detection and restart recovery. |
| **V7.2 — Recommend** | Predictive comparison, evidence-backed investigation, reviewed recommendations and incident history | Validate on unseen workloads. Explain rejected recommendations. No automated service changes. |
| **V7.3 — Controlled intervention** | One reversible response on the isolated shop, qualified paired trials and operator console | Permit automatic **lab** use only after all release gates. Otherwise stay in observation or recommendation mode. |
| **Company pilot — separate approval** | One named team, one environment, real traffic and measured operating costs | Read-only shadow deployment first. No direct jump from lab results to real automatic action. |

## 3. Architecture and ownership

```mermaid
flowchart TB
    subgraph Clients["Instrumented applications"]
        Shop["Gateway · identity · catalog · orders · payment simulator · workers"]
        Other["Second application / adapter"]
    end
    Shop --> Ingest["Authenticated telemetry intake"]
    Other --> Ingest
    Ingest --> Buffer["Durable outbox → event stream"]
    Buffer --> Facts["Validated events and causal windows"]
    Facts --> Detect["Rules · anomalies · forecast"]
    Detect --> Cases["Incident correlation and operator inbox"]
    Cases --> Investigate["Evidence and cause hypotheses"]
    Investigate -. optional .-> Advisor["Local language advisor"]
    Investigate --> Proposal["Prevention proposal"]
    Proposal --> Gate["Independent policy and approval"]
    Gate -->|only isolated shop| Lease["Time-limited reserve permit"]
    Lease --> Shop
    Shop --> Witness["Independent order receipts and client timings"]
    Witness --> Verify["Verification and paired evaluation"]
    Lease --> Verify
    Verify --> Cases
    Cases --> UI["Operations console and audit trail"]
```

- **Application plane:** owns orders, fake payment receipts, accepted jobs and their completion. Its primary path must continue during a monitoring outage. Monitoring never receives database credentials.
- **Observation plane:** accepts allowlisted structured telemetry, validates it, records receipt, publishes durable events and builds time-bounded views. No actuator privileges. Batch analytics and model training run separately.
- **Decision plane:** deterministic detection, optional models, incident correlation and a versioned proposal. The advisor cannot call tools or modify a proposal. A failure here must be visible as degraded coverage.
- **Control plane:** verifies identities, environment, policy, release evidence and freshness. The lab worker can consume one narrow permit; it cannot interpret text or a supplied command. Losing the control plane ends reserve work locally.
- **Evidence plane:** a separate observer reads client outcomes and job receipts. Raw future labels, fault schedules and counterfactual outcomes cannot enter model inputs. Operational verification publishes a redacted result only after the observation period.

For the first pilot, use one host with separate processes, stores and credentials. Keep the existing academic server on `127.0.0.1:8765`, the new console/API on `127.0.0.1:8770`, and the shop gateway on `127.0.0.1:8780`. No production network access. The [execution plan](docs/plans/v7-incident-platform.md) fixes the development stack and exact checks. A single host is a failure domain, not a high-availability claim.

## 4. Reference application and business truth

The shop must process real local requests, perform durable state transitions and run a background queue. It must not merely print a scripted log sequence. Use synthetic identities, products and payment tokens only. No real orders, cards or money.

**Journey:** sign in → browse a product → submit with an idempotency key → get a simulated authorization → commit an order and fulfilment job atomically → return an order receipt → complete the job → query status. Retrying a timed-out submission must return the original result, never a second charge or job. Failed payment cannot produce a fulfilled order. Reconcile every accepted order against exactly one pending or completed job.

| Incident family | Independent service-level indicator | Proposed lab breach | Allowed response |
|---|---|---|---|
| `fulfilment_delay` | Fraction of accepted orders still unfinished 120 s after acceptance, including those never completed | >5% over the last 5 min of matured deadlines, ≥20 due, sustained 60 s | Investigate; conditional reserve when local backlog is the supported cause |
| `checkout_errors` | Failed or timed-out valid checkout attempts / valid checkout attempts, counted at the client | >2% over 60 s, ≥50 attempts, sustained 30 s | Investigate and notify |
| `checkout_latency` | Client P95 for successful checkout requests, plus failures shown separately | >1,000 ms over 60 s, ≥50 successes, sustained 30 s | Investigate and notify |

Measure every 5 s using UTC. Record **onset** at the first qualifying tick, **confirmation** when the condition has persisted for the stated duration, and **recovery** after 120 s of consecutive healthy eligible ticks. Merge a recurrence before recovery into the open episode. Insufficient volume means `unknown`, never healthy. Break pending confirmation/recovery streaks on missing evidence. A confirmed incident stays open through missing data. Right-censor incomplete horizons. Use onset, not confirmation, when awarding early credit.

The detector estimates these conditions using telemetry available to it. The evaluator derives truth separately from the load client's send, timeout and receipt times and the shop's append-only order acknowledgements. It never labels an episode solely because a fault was injected or a detector raised an alarm.

**Example:** at 10:00 the queue’s arrival rate starts exceeding completions. At 10:02 a forecast cites growth, oldest age and healthy downstream latency. The operator sees a prediction, not a confirmed outage. If the protection gate refuses action, show the exact failed check. If a permitted reserve starts at 10:03 and the matched passive run first breaches at 10:09, score early prevention only if the treated run has no breach through the common end. An intervention starting at 10:10 is mitigation at best.

## 5. Integration contract

### 5.1 Signals and data ownership

| Signal | Minimum useful data | Purpose |
|---|---|---|
| Structured logs | Level, stable event code, operation, optional trace reference | Error changes, retries and state transitions |
| Metrics | Name, value, unit, interval, bounded dimensions | Rates, queue depth, oldest age, saturation, CPU, memory, disk, pool usage |
| Traces | Trace/span/parent IDs, operation, dependency, duration, result | Find where latency accumulates across services |
| Changes | Deployment/configuration event, version, resource | Correlate incidents with recent changes without assuming causality |
| Business events | Pseudonymous transaction reference, stage, result, elapsed time | Measure accepted, completed, rejected and delayed work |

`POST /v1/telemetry` accepts a versioned JSON batch over the local authenticated interface. A source registry binds credentials to one organization, environment and service, allowed instances, operation names, signal types, units and rate limits. Never derive authority from a payload. A connector may map an existing application's export into this schema; adopting the reference application's internals is unnecessary.

```json
{
  "schema": 1,
  "events": [{
    "id": "c8a53aa0-7bc2-47e3-b7b2-9772264fbeb4",
    "service": "fulfilment",
    "instance": "worker-a",
    "at": "2026-12-13T10:02:00.000Z",
    "kind": "metric",
    "operation": "process",
    "data": {"name": "queue_depth", "value": 84, "unit": "jobs", "interval_s": 5}
  }]
}
```

- Server stamps `received_at`, source identity, scope and schema revision. Preserve original event time, durable availability time, decision time and actual publication time separately. Unique key is `(organization, environment, source, event_id)`. Same content is a no-op; different content under the same key is a conflict.
- Reject unknown keys, non-finite values, unregistered metrics, excess dimensions, credentials, raw request bodies and personal or payment data **before** persistence. Use controlled event codes instead of arbitrary text. Quarantine contains only a digest, reason and time. No secrets in metrics, traces, prompts, errors, exports or URLs.
- Limit a batch to 100 events and 256 KiB. Validate atomically. `202` means durable local acceptance with receipt and counts, not successful processing downstream. `401/403` identity/scope, `409` conflicting replay, `413/422` size/schema, `429` rate limiting and `503` capacity/unavailable. Publishers retry transient failures with the same IDs. A full buffer must produce an explicit coverage alarm.
- Keep raw telemetry for 7 days, derived windows for 30 days and redacted incidents/actions for 90 days in the lab. Purge by recorded receipt time; do not delete pending outbox records, active incident evidence or unresolved action history. Store immutable study reports separately. Company retention requires owner approval.

### 5.2 Time, delivery and availability

At tick `t` the feature builder sees `[t−window,t)` only, with `received_at ≤ t` and data committed to the detector by `t`. No retroactive notifications. Late data can enrich a historical view marked as such. Incoming clock skew beyond 5 s in the future is rejected. Samples older than 30 s on arrival are history-only. Deduplicate across retries, restarts and consumer replays. Persist processed IDs and projections together before advancing the consumer checkpoint. On expiry of the deduplication window, historical records cannot re-enter live decisions.

Require a fresh heartbeat and complete required signals for actionable decisions. Report `cold_start`, `insufficient_volume`, `stale`, `partial`, `ready` and `unavailable` separately. Measure the platform itself: intake rejections, gaps, oldest pending event, consumer lag, invalid outputs, decisions skipped, storage pressure and action reconciliation. If required signals disappear, trigger a telemetry-health incident through an independent local status path.

## 6. Detection, prediction and investigation

**Detection** asks whether a customer-impacting condition is happening now. **Prediction** asks whether a new fulfilment breach will begin in 5–10 minutes. **Prevention** asks whether an action changes that outcome. Each has a different denominator.

1. Run explicit service-level rules first. Separate `degraded` indicators from `confirmed` breaches. Publish detection without waiting for a model.
2. Compare a robust rolling baseline, an unsupervised anomaly score, a queue trend forecast and a supervised predictor on the same causal windows. Unusual behavior alone cannot page an operator or trigger reserve. Retain the simplest method meeting the gates.
3. Group by organization, environment, journey and incident family. Attach related service symptoms through a registered dependency or matching trace. Do not merge unrelated incidents on time proximity alone. Emit one initial page, then only severity changes or reminders at least 15 minutes apart. Deduplicate forecasts per service/family for five minutes. Acknowledgement suppresses reminders, not recovery checks.
4. Persist the incident timeline: `open → acknowledged → investigating → monitoring → resolved`. Recovery is observed independently of an operator’s acknowledgement. Record the owner, severity, first/last evidence, missing data, affected orders, forecast horizon, rule/model versions, decisions, action cost and reason for closure.

| Role | Bounded output | Failure behavior |
|---|---|---|
| Investigator | Correlated measurements, recent changes and trace IDs | Show partial evidence and its age |
| Predictor | Forecast or abstention, horizon, threshold and version | Fall back to qualified rules; never invent a score |
| Cause analyst | Ranked hypotheses with supporting **and contradicting** evidence, or `unknown` | Conflicting or absent evidence prevents a causal claim |
| Prevention agent | `observe`, `request_reserve`, `release_reserve`, `escalate_review` with fixed reasons | No suitable response means observe or escalate |
| Verifier | `improved`, `no_improvement`, `worse`, `inconclusive` based on independent outcomes | Stop the lease and escalate on harm or unavailable verification |

These are software responsibilities, not five language models. Run the first version deterministically. A local language model may summarize the investigator's redacted snapshot asynchronously using only known IDs, enumerated causes and a strictly validated schema. Time out after 30 s; reject hallucinated references, mismatched reasons and expired versions. Never let a model page, approve, execute or select a target. Track advisor performance separately from incident quality.

## 7. Control policy

| Mode | Behavior |
|---|---|
| `observe` (default after install, restart or invalid evidence) | Detect, record and notify. No action permits. |
| `recommend` | Display proposals, expected benefit, uncertainty, risk, cost and refusal reason. Only a separately qualified lab request with a second operator's approval may obtain a single-use permit. |
| `automatic_lab` | Only the explicit lab deployment, frozen qualified detector and independently promoted policy may issue permits without per-request approval. Never enabled by an evaluation job. |

**One allowlisted action:** temporarily allow one pre-existing standby consumer to claim jobs from the original fulfilment queue. No creation or deletion of orders, queue bypass, payment retries, arbitrary scale operations, shell commands, network addresses or configuration supplied by an agent. Changes to payment routing, database pools, deployments or infrastructure are outside this release.

Every authorization must match a stored fresh forecast, current service/version, registry, incident revision, eligible environment, healthy dependencies, fresh measurements and remaining budget. Require rising backlog and positive net arrivals, with headroom downstream. Deny on uncertainty, clock disagreement, stale approvals, cancellation, policy drift or missing audit storage. The same checks apply immediately before activation.

- Reserve setup 30 s, maximum lifetime 300 s, one active lease per queue, ≥600 s between starts, maximum two starts per rolling hour per queue. Count failed activations and time spent even when the standby cannot help. Charge shared reserve across instances, not per process.
- Store a unique action key and intended outcome durably before issuance. Authenticate the worker independently. Use one-use permit IDs, absolute expiry, monotonically increasing fencing tokens and a local expiry timer. On uncertain delivery, reconcile by key; never issue a replacement blindly. On restart revoke pending work and reconcile running leases before accepting any new request.
- Stop new reserve claims on expiry, operator stop, stale data, failed verification, lost controller heartbeat or degraded downstream performance. Finish or safely return in-flight jobs under the same idempotency rules. Automatic release does not require another approval. Record proposal, approval, refusal, activation, release, verification and final job accounting.
- In the UI report post-action improvement as an observation. Only the evaluator with matched controls can estimate avoided incidents.

## 8. Operator experience

Provide a separate French operations console, usable at 360 and 1,280 px, with keyboard navigation, text equivalents, explicit UTC times and no color-only status. Prioritize:

1. **Service health:** service objectives, counts and denominators, data freshness, queue growth, last deployment and platform health.
2. **Incident inbox:** prioritized active incidents, affected journey, owner, predicted vs confirmed, alert age, acknowledgement and history.
3. **Investigation:** synchronized signals and traces, relevant change markers, evidence IDs, hypotheses, conflicting evidence and gaps. Clearly label optional advisor text and stale results.
4. **Decision and audit:** proposed action, time remaining, expected cost, failed gates, review controls by role, emergency stop and verification. No action control for external sources.

Support refresh, reconnect, duplicate delivery, missing evidence and stale browser revisions without duplicating rows, actions or acknowledgements. Show a persistent distinction between `live lab`, `recorded`, `shadow` and `test fixture`. Customer data and evaluation truth never appear in a model explanation.

## 9. Acceptance gates and measurement

The following are **proposed targets**, not measured performance or customer commitments. Lock the workload mix, model, threshold, policy, software versions, hardware, costs and analysis before each holdout. Report each incident family and environment separately, including failed runs and uncertainty.

| Gate | Required result for promotion |
|---|---|
| Integrity | Zero lost accepted orders, duplicate payments, double completions, unauthorized actions or cross-scope disclosures. Reconcile every accepted telemetry ID to pending, processed or explicit quarantine. |
| Detection | ≥90% confirmed-episode recall and ≥85% useful page precision, <1 non-useful page per monitored service-day. P95 from independent confirmation to first published matching page <5 s in real time. Show onset-to-page and intake-to-decision separately. |
| Forecast | ≥85% unique useful warning precision, ≥50% recall across **all** fulfilment episodes, <1 non-useful warning per monitored service-day; useful lead 300–600 s at publication. Show coverage and recall conditional on observable evidence too. |
| Evidence | Each promoted family: ≥50 independent positive workloads and ≥30 observed service-days per main and shifted cohort. Report 95% intervals by workload, misses, duplicates, late results, coverage, censoring and data-loss sensitivity. An incomplete cohort cannot qualify. |
| Reliability | At the reference load, ≥99% of required measurement intervals usable outside injected outages. Recover 60 s of broker outage within 120 s after restoration with no unaccounted IDs, duplicate operator pages or stale actions. |
| Prevention | On both new paired cohorts, lower 95% bound of net early avoidance >0, zero induced breaches, no lower completion count or increased backlog at common end, restricted P95 ≤105% of passive, reserve duty ≤10%, all integrity gates pass. Require ≥50 passive-positive workloads per cohort. |
| Recovery | Report time to sustained recovery, including unresolved cases censored at the common end. Target ≥30% lower restricted mean time to recovery on a **separate** post-onset mitigation trial. Never compute recovery time only among the successful cases or count prevention as zero-duration recovery. |

**Evaluation rules.** Credit at most one page or warning per episode. Detection matches the first publication from confirmation through recovery or the common observation end. Count earlier predictions separately. Match forecasts only to the next onset outside an active episode. Count late, repeated, ongoing and unmatched notifications against the burden budget. Report right-censored notifications separately and include a pessimistic sensitivity analysis. Never drop uncovered incidents. Do not infer quality from window accuracy.

Compare passive, shadow, reactive, fixed proactive and feedback policies on identical demand, service and failure inputs. Distinguish prevention before onset, mitigation after onset, spontaneous recovery, displaced failures and induced incidents. Measure offered as well as accepted orders, timeouts, error rate, all-arrival restricted delays, jobs unfinished, reserve seconds and cost per net avoided workload. Prefer the simpler passing intervention unless feedback proves added benefit. No automatic efficacy claim from synthetic scenarios alone.

## 10. Company deployment boundary

The lab uses separate scoped credentials and an audit trail. The pilot must tolerate source disconnects, duplicate and out-of-order events, a slow advisor, consumer restarts, full buffers, stale browser sessions and control-plane failure. No secret, real payment or unredacted customer record belongs in the lab.

Before connecting a company system, obtain a named service owner, measurable objectives, data classification and retention agreement, integration permission, incident routing and on-call coverage. Replace local identities with company identity management, use encrypted authenticated transport, segregated networks, least-privilege service identities and independently retained audit records. Prove backup restore, failover, load limits, recovery objectives and operator stop in staging. Deploy read-only for at least 30 days and requalify on representative local incidents; extend the observation period if support is insufficient. A production change requires its own reviewed runbook, rollback drill, limited rollout and explicit authorization.

**Not in V7:** a public multi-tenant SaaS, real payments, production writes, autonomous deployment rollback, arbitrary runbook generation, universal crash prediction or claims of high availability. The definition of done is a reproducible engineering decision for each gate, including a documented refusal when evidence is weak.
