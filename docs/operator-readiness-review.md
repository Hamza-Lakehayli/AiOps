# AiOps review: can it prevent an outage?

14 December 2026 · `main` at `9ce1ddf` · [Implementation plan](plans/operator-readiness.md)

**Verdict: useful for finding and investigating problems, uneven at warning ahead of time, and not yet a self-healing platform.** The strongest demonstrated capability is explaining a measured slowdown. The best prevention result is a temporary second consumer in a disposable queue. There is no evidence here that the console prevents crashes in arbitrary applications.

The relevant product is the French V9.1.3 console served by `ops86.server`. On this machine the three monitored HTTP targets included the console itself, the investigation demo and Rejeu BGL. A successful request to the BGL web page tells us that the page answered, not that events are advancing through the replay. For each real application start with a user-visible success measure (completed orders, processed events, or valid responses), its dependency timings, and a leading indicator such as backlog age, pool wait or memory headroom.

## Findings in priority order

### 1. High — a decision can be based on superseded measurements

- `ops86/monitor.py:175–222,454–480`: forecast approval checks the age of the saved projection. In a temporary workspace, 17 HTTP durations increasing from 250 to 410 ms at two-second intervals created a pending plan against 500 ms. Ingesting **15 ms** one second later and deciding before the next forecast update returned `approved`. The next update correctly ended the projection as `eased`. This saved an incorrect decision; it did not execute a change.
- `ops86/monitor.py:370–371,498–499`, `ops9/shadow.py:42–69`: an estimate for **52 queued jobs** remained visible after an accepted measurement reported **zero jobs and zero age** without `queue_window`. The cache only sees events with throughput windows. Expiry after ten seconds limits but does not eliminate the contradiction.
- Revalidate against the latest accepted, scoped measurements under the same lock as the write. Withdraw contradicted estimates immediately. Keep the existing incident-specific expiry, rejection on restart and refusal path.

### 2. High — confirmation can mix different problems

`ops86/monitor.py:298–347,382–421` counts consecutive bad samples per application/service, not per symptom. A separate check protects an existing proposal from renewal by a different symptom, but it does not protect the initial diagnosis.

| Temporary HTTP probe input, 500 ms limit | Observed result |
|---|---|
| 404 in 12 ms, then 200 in 750 ms | A latency case eligible for review after just one slow sample |
| Two 503s, 22 seconds apart | Confirmed despite the probe being stale after 10 seconds |
| Two 700 ms successes, then four fast 503s | Original timeout remains the only diagnosis. Approval correctly suspends; the new sustained failure is hard to see. |
| Two fast 404s | Incident opens while the application table reports 0% errors |
| 29 successes, one 503, then successes at 2 s intervals | The next 200 confirms `error_rate`. The one failure is 3.33% of 30 probes, above the 2% rule. The case closes 64 seconds after the failure. |

The last case is a real **window** breach, not evidence of two failed requests. In `ops84/stream.py:138–145` the rate counts 5xx; the HTTP probe treats 4xx as failure too. `Application.describe` and `static/live.js:387` display the narrower rate. Separate probe failure, rolling 5xx, and latency. Keep the original evidence, show changes in the same incident, and require fresh corroboration for each recommendation. On this cadence a 2% limit effectively means zero 5xx; make the sample size and count visible. Do not silently change a documented SLO.

### 3. High — short-lived projections look more actionable than they are

`ops86/agent.py:119–141` extrapolates from endpoints, checking only the first, middle and last values for direction. It needs six rows, ten seconds of coverage and an ETA of at most three minutes. `ops86/forecasts.py:59–118` requires ten seconds in the imminent band before proposing a plan. These are heuristics. Shop probabilities, BGL models and reviewed baselines do not predict generic CPU or HTTP incidents.

Direct trials with two-second samples, a 90% CPU limit and the real forecast lifecycle:

| Input | First warning | First proposal | First crossing |
|---|---:|---:|---:|
| 50, 51, 52, …, 93 | 10 s | 30 s | 80 s |
| 50, 55, …, 95, 95 | 10 s | None | 16 s |
| 30 samples at 50, then 94 | None | None | 60 s |
| 50, 51, …, 81, then flat | 10 s | 30 s | Never |

- `50,60,70,75,89,84,80` still predicts **90 in 4 seconds** on the last point. Six rows at just two timestamps also produce an ETA. The detector should distinguish a raw watch from an actionable warning. Abrupt failures may have no measurable precursor.
- `ops86/monitor.py:454–463`, `ops86/predictions.py:59–75`, `ops86/forecasts.py:73,82`: the forecast loses the rule comparator. In `knowledge/cold-start/dispatch.md`, routing CPU **above** 90% is a breach. At exactly 90% the detector said no breach while the UI data said `reached` and history said `crossed`.
- A read-only snapshot of the latest **200** ended projections on port 8790 contained **178 eased, 12 withdrawn, 10 crossed**, median lifetime **2.0 s**; four had plans. Only 3 of 24 incident records had first-signal metadata. These are capped, mixed-version histories without independent outcome labels. **10/200 is not precision**, and an eased forecast is not a prevented incident.
- `operator.js:73–90` suppresses forecast tasks whenever any incident or eligible decision exists. A risk in a second app can disappear from “À votre attention” when it matters. Keep one visible imminent risk and link to the remainder.

### 4. High product gap — approval is a record, not a repair

`ops86/operations.py:8–73` selects fixed catalogue text; `Monitor.decide` persists a decision with `authority=False`. Some options, such as adding a validation check for the next release, are future prevention work, not immediate mitigation. No operational actuator, outcome witness or rollback is connected to this approval. V7 has a separate qualification/lease design (`ops7/policy.py:60`, `ops7/leases.py`); it does not turn the V9.1 console into an executor.

**What actually worked:** fresh `lab9.sandbox.Sandbox` runs at default timing reconciled 100 jobs per arm. Pressure went from **43 late to 0** and withdrew on drain. A stalled reserve withdrew on no progress, **42 late to 42**. A benign workload abstained. These are mechanics checks on one workstation.

The independent `reserve01` audit reconciled **2,176 paired comparisons** (1,088 held-out workloads also replayed with impaired telemetry). The [published paired results](v9-prevention.md#évaluation-reserve01) show 145/158 progressive and 98/162 abrupt episodes avoided under intact telemetry. The simpler feedback policy had fewer late jobs than the learned candidate in **all four regimes**. Between **42% and 55%** of candidate starts, depending on regime, were on controls without a confirmed incident (115/273 to 196/358). This is a cost signal; absence of an incident alone does not prove zero benefit. The voting and PostgREST transfers abstained on all 2,712 observations. That tests scope, not benefit.

Prioritize one reversible response: temporary capacity on a documented FIFO worker. Connect detection to the action in an isolated end-to-end trial. Compare against doing nothing and a simpler controller, including operator delay, unneeded starts, regression and cost. Require measured improvement before any deployment decision.

### 5. Medium — Nemotron is reachable; its check ranking is more reliable than its prose in this sample

The existing 8790 process was launched with `--shop --advisor local`. I tested `nvidia/nemotron-3-ultra-550b-a55b` separately on synthetic data using `python -m lab88.demo --port 18791 --advisor nvidia`. `ops8/nvidia.py` connected successfully. The original server was left running.

- On all four demo incidents the background report had `model_selected=true` and final status `rejected`: ordering accepted, generated steps rejected. The browser's **Quel impact ?** on `catalog` fell back to the correct local 455 ms against 300 ms.
- In six additional direct calls on `catalog` and `facturation`, **2/2** check choices (`lock`, `pool`) and **2/2** conditional impact answers passed validation. **0/2** resolution replies passed. Both supplied three steps where the parser accepts one or two; one also used internal metric identifiers. Transport took 1.05–4.06 s per call. This small sample is neither a quality benchmark nor a comparison with Ollama. Passing a format check does not establish truth.
- `ops86/investigate.py:248–293` requests one short check, validates a narrow vocabulary and permits a missing `ref` even when references exist. `operations.py:76–98` combines two different stages in a single final status. Prefer explicit selection from grounded checks with local wording, separate statuses and one bounded call for comparisons. Keep raw questions, documents, identifiers, measurements and logs local. Never let model availability gate detection.

### 6. Medium — the interface makes the operator reconstruct the investigation

**Observed in browsers:** 13 primary destinations in five groups, a 226 px desktop rail, and four consecutive **“Rejeu BGL · http”** links on the live overview. The demo list has no checkboxes or agent. Expanding a row and clicking **Preuves et questions** replaces the list and filters. At 390 × 844 the catalogue chat started around y=2,157 px and its form around y=2,555 px. No page-level horizontal overflow on the incident list at 320/390/768/1440/1920 or on the 13 demo destinations at 390; no browser warnings or errors in the sampled flows. This was a functional walkthrough, not a full accessibility certification.

| Source | Change |
|---|---|
| `ops86/static/operator.js:21–59` | Put the event in the link: **« Délai HTTP dépassé »**, **« Analyse locale utilisée »**, **« Plan expiré sans décision »**, **« Retour à la normale confirmé »**. Move Rejeu BGL · http, time and detail below. Distinguish ranking accepted from full fallback. |
| `static/live.js:43–60,210–269,1244–1263`, `index.html:43–58` | Four primary destinations: **Vue d’ensemble, Applications, Incidents, Prévention**. Keep forecasts one click from the overview and under Prévention. Put secondary tools behind contextual links and a collapsible **Plus**. Preserve hashes and badges. |
| `static/signals.js:239–265,290–325`, `live.css:428–435` | Separate checkboxes from disclosure. The full-row pseudo-element would cover a new checkbox. Keep evidence and next check in the row; put lengthy sections behind disclosures. |
| `static/live.js:830–1011,1212–1221,1375` | Mount the agent next to the queue. Distinguish expanded, checked and focused incidents. Preserve drafts, selection and focus through two-second refreshes. Use a same-screen sheet on phones. |
| `ops86/server.py:311–335`, `ops86/monitor.py:224–242` | Current API and history belong to one ID. A comparison needs one bounded request, case-qualified references, evidence of shared traces, explicit differences and no writes to individual histories. |

**Suggested interaction:** check `storefront` and `catalog`, ask **« Ces incidents sont-ils liés ? »**. The answer should identify the shared request and the nested 455 ms call inside the 520 ms request, cite the 245 ms measured lock wait against 150 ms, and say that the blocking transaction is unknown. Checking an unrelated case should add a separate finding, never an inferred shared cause.

## Verification record

| Check run from repository root | Result |
|---|---|
| `python -m pytest -q tests -rs --tb=short` | 407 passed, 8 skipped, 94.55 s. Five opt-in Kafka checks and three lakehouse checks requiring Kafka/MinIO/Spark. Docker Desktop Linux engine unavailable. |
| `python -S -m lab87.study verify --study generalize02` and `python -S -m lab88.replay` | Verified the same 120 recorded reads: 6/6 persistent locks supported when wait measured, 6/6 non-lock slowdowns opposed, no incidents on 12 brief/normal controls. Latency alone left all 12 long cases unresolved as to mechanism. No new field data. |
| `python -m lab91.compare --verify` | 16 frozen synthetic forecast snapshots reproduced. |
| `python -m lab9.study verify --study reserve01`, `python -m lab9.audit`, `python -S -m lab9.transfer` | Verified the release, pair counts and negative transfers described above. |
| `python -m ops8.nvidia probe`, synthetic demo, direct `recommend` and `answer` | Connected; mixed validation as described above. No operational decisions submitted. |
| Temporary `Monitor`/`Forecasts` workspaces, FIFO sandbox, browser walkthrough | Reproductions above. A process-only change reducing the forecast horizon to 20 s broke the existing 66 s prediction test; no source edited. |

The verified [V8.7 study](v87-generalization.md#filtrage-des-écarts-comportementaux) also reports false indications on 40/40 sustained benign drift episodes even with persistence. Keep learning advisory. No authenticated live shop campaign, fresh external infrastructure/fault campaign, or production crash-prevention rate was verified. Run the skipped integrations on the provisioned environment before claiming full coverage.

## Thesis addendum — is the present evidence enough?

**Enough for a prototype demonstration of monitoring and diagnosis, not enough to demonstrate crash prevention.** These tests answer different questions:

| Evidence | What it can establish | What it cannot establish |
|---|---|---|
| BGL chronological replay | Real historical log ingestion, timing, throughput, alert prediction and false notifications | Whether an intervention changed the fate of a running process. BGL labels are alert episodes, not crash labels. |
| `lab88.demo` and fixed examples | Reproducible explanation and UI behavior | Independent discovery of an unannounced failure. The demo inserts incidents at startup. |
| `shop/` and `lab7/stack.py:31–45,85–94` | Real HTTP, orders and worker receipts; the soak harness also schedules slowdowns and errors | An unmodified shop process crashing and surviving because of a preventive intervention |
| [Voting application](v86-transfer.md) and [PostgREST](v87-generalization.md) | Prior independent application and infrastructure tests, including 547 reconciled votes and 120 reads | Fresh live prevention on an independent product. Replaying their measurements is not a new trial. |
| Fixed-batch FIFO sandbox | Real worker start/withdrawal and late-job counts | Prevention of a process crash under a measured, evolving workload |

### Dataset inventory verified locally

Read-only queries against the local `artifacts/logml/bgl.sqlite` (not part of a fresh clone), using the boundaries in `artifacts/logml/splits.json`:

| Slice | Events | Locations |
|---|---:|---:|
| Entire database | 4,747,963 | — |
| Full chronological test period, 42.94 days | 482,331 unique event IDs | 67,153 |
| Existing 5% hash cohort in the test period | 24,150 | 3,444 |
| Current location across the entire test period | 103 | 1 |
| Current default clip | 35 | 1 |

`artifacts/demo/scenario.json` already spans seven days and four hours, but `logml_demo/scenario.py:160–233` filters to **one** sparse location. Restarting the default run selects the same interval. I found no evidence of an automatic infinite loop; the 8765 API reported no current run at inspection. The 773 decisions are rolling-window evaluations, not 773 unique logs. Increasing the duration at this location alone will not solve the repetition.

The full test interval is `[1132680000, 1136390406)` UTC epoch seconds. Eight events occur in the last partial minute. A single 24-hour block starting eight days into the split contains 270,555 events (56.1%). A 30-minute interval beginning at `1133447900` contains 52,494 distinct locations. Do not pool node histories or let the burst dominate the quality headline. The existing 1,592 labeled test episodes cover the configured cohort, not every location. The [published independent slice](bgl-v6-results.md) also shows why denominators matter: the severity rule anticipated 24 of 80 episodes with usable prior data, but only 24 of 1,435 overall.

**Recommendation:** replay the entire test period once with pause/resume and an explicit rewind. Measure transport on all events and label-based performance only where truth is defined. Separately run fresh paired copies of the shop workload against two real resource limits and a queue slowdown. Let the jury choose a workload and seed. Show observed process exits, client work, applied action and continuity live. See [long replay](plans/operator-readiness-4.md) and [live defense protocol](plans/operator-readiness-5.md). These are planned checks, not results.
