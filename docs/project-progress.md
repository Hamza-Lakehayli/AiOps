# Project overview and progress

**V6 decision:** [detection readiness](detection-readiness.md) · [location-disjoint comparison](bgl-v6-results.md) · [worker qualification](worker-v6-results.md) · [paired study](prevention-results.md) · [execution record](plans/v6-detection-prevention.progress.md). Retain the severity rule for BGL. The separate FIFO lab is observation-only. On 480 fresh workloads all five arms respected the refusal; prevention efficacy remains untested. The two scripted recordings are engineering fixtures.

**Current status:** The BGL benchmark, live Kafka dashboard, synthetic log emitter, and experimental Qwen mode are implemented. Spark writes Delta Bronze/Silver/Gold on MinIO, and the 35-log parity check passed. SQLite remains the default replay source; the verified Silver export is available as a separate option. MLflow tracks the existing experiments locally. See the [active specification](../SPEC-v4.md) and [verification record](plans/bgl-platform-completion.progress.md).

## What this project is about

The project investigates how to collect and display logs and whether they provide enough advance warning to anticipate an alert. The current prototype uses public Loghub Blue Gene/L (BGL) logs. Its prediction target is **a future BGL alert episode**. The next application will emit structured logs for controlled scenarios; it is not an OCR or document-processing service.

## What has been implemented

| Milestone | Status | Delivered |
| --- | --- | --- |
| V1 — Offline benchmark | Complete | Parsed `BGL.zip` into SQLite, separated events from alert labels, created chronological train/validation/test splits, trained two Random Forest variants, and compared them with a severity-count rule. Frozen models, thresholds, reports, and per-decision predictions are available locally. |
| V2 — Kafka-backed replay | Complete | **Tester les modèles** starts a real Kafka replay without Qwen; **Tester les modèles + agents Qwen** adds experimental evidence analysis. |
| V2 — Dashboard and longer scenario | Complete | The dashboard opens with the live log feed, followed by processed-line totals, observed warnings and errors, and a severity summary. Model warnings are shown separately; detailed scores, the chart, and the full benchmark can be expanded. |
| V3 — Live prediction and simulated response | Complete | The dashboard shows a live BGL forecast score and the severity rule side by side. The rule issues simulated operator review requests and the dashboard shows whether an observed episode followed one with enough lead. The [V3 retrospective comparison](bgl-early-warning-results.md) kept the rule: it anticipated 23 of 78 actionable episodes versus 3 for the learned candidate. |
| V4 — Qwen and warning quality | Complete for the BGL prototype | Two replay modes, grouped review requests and an ordered Qwen queue covering 35 logs in 33 windows. Qwen remains experimental. |
| Log-emitting application | Implemented | Four deterministic scenarios, with reference incidents kept separate from model inputs. |
| Spark/Delta and MLflow | Implemented | Bronze ingestion, Silver validation/quarantine, Gold features and frozen scores on MinIO. Ten aggregate runs imported to MLflow without retraining. |

The **default replay** covers 35 real lines from one held-out BGL location between 24 November and 1 December 2005: 23 `INFO` and 12 `FATAL`. It takes about **4 minutes 32 seconds after loading and warm-up**; quiet periods are accelerated without changing the original timestamps or event order. In the verified run, all 35 lines were consumed and **773 decisions** were scored. The opening sequence starts with `INFO` logs, then the hybrid emits a simulated warning at 00:13 UTC, **5 minutes 30 seconds in dataset time** before the first `FATAL` at 00:18:30 UTC on 24 November. This is a selected illustration, not an estimate of real-world performance.

**Verification:** The opt-in real-Kafka suite passed 97 tests; the skipped lakehouse checks passed in separate Spark/MinIO runs. The lakehouse matched 35 BGL logs and 773 decisions and resumed from the same checkpoint without duplicating records. An independent Kafka replay completed from the Silver export with the SQLite event reader disabled. Bronze and Silver reconciled [100,000 synthetic load logs](../artifacts/logml/lakehouse/load.json) with zero offset lag. See the [execution record](plans/bgl-platform-completion.progress.md) for all evidence and its limits.

## Current architecture

```text
Offline (V1)
  BGL.zip → parser → SQLite events → temporal windows → features + MiniLM embeddings
                  └→ SQLite labels → future alert targets
  Features + targets → train on past data → select thresholds on validation
                     → held-out test with frozen models and thresholds → report + trace

Live demo
  Browser → FastAPI run service → start replay producer
  SQLite / Silver export / synthetic → producer → Kafka → consumer + frozen models
                                                       ├→ consumed logs and counts
                                                       └→ fresh window scores
                                                 Kafka → Spark → Delta on MinIO
  Held-out reference episodes → observer driven by the consumed replay clock
  Logs, counts, scores, revealed episodes, and full V1 report → FastAPI → browser
```

1. **Data and training (`logml/`).** Logs and reference labels are stored separately. Each decision uses the preceding 30 minutes of logs for one BGL location. The pipeline scores at one-minute intervals and targets a new alert episode within the next 10 minutes. The three variants are a severity-count rule, a Random Forest on structured features, and a Random Forest on structured features plus pooled 384-dimensional MiniLM embeddings. Thresholds are selected on validation and frozen before testing.
2. **Replay and transport (`logml_demo/scenario.py`, `logml_demo/replay.py`, `infra/compose.kafka-demo.yml`).** A producer reads the prepared excerpt from SQLite and publishes ordered log, clock, and end records to a dedicated Kafka topic for the run. Apache Kafka 4.1.1 runs in Docker Compose on `127.0.0.1:29092`; Spark is not required for this demo.
3. **Scoring and observation (`logml_demo/scoring.py`, `logml_demo/service.py`).** The consumer builds rolling windows from Kafka records and scores them with the frozen models. The live path does not read `predictions.csv`. A separate observer reveals reference episodes only when the consumed replay clock reaches them. The service keeps counters and bounded recent history for one run at a time.
4. **API and dashboard (`logml_demo/api.py`, `logml_demo/static/`).** FastAPI serves the local page and endpoints for starting and stopping runs, checking status, reading recent events, and loading the full benchmark. The browser polls those endpoints. **Observed severity** summarizes levels already present in consumed logs; a **simulated model warning** means a score crossed its frozen threshold and passed the warning cooldown. Neither is a remediation action.

## What the held-out benchmark showed

The test covered **379,243 scoring windows** and **1,592 BGL alert episodes**. Only **155 episodes** had usable preceding-log coverage under the chosen window protocol.

| Variant | Window PR-AUC (average precision) | Covered episodes anticipated | Median warning lead |
| --- | ---: | ---: | ---: |
| Severity-count rule | **0.00917** | **23/155 (14.84%)** | 371 s |
| Structured Random Forest | 0.00484 | 10/155 (6.45%) | 372 s |
| Random Forest + MiniLM | 0.00339 | 5/155 (3.23%) | 47 s |

The simple rule outperformed the hybrid on the full test, even though the hybrid produces an early warning in the selected live clip. That is why the dashboard presents the clip and the full benchmark separately.

## What comes next

1. **Evaluate the synthetic source independently.** Vary run seeds and volumes, keep reference labels separate, and avoid treating scores from BGL models as demonstrated predictions for the simulated service.
2. **Extend the distributed benchmark.** Reconcile additional locations and interrupted workloads before changing the default source. Bronze streams; Silver and Gold materialize completed runs on demand. Do not infer sustained throughput from a finite replay.
3. **Keep evaluating Qwen separately.** Track validity and timing by model without overwriting the frozen BGL benchmark or promoting a development-only revision.

```text
Target architecture
  Log emitter or BGL replay → Kafka → live scoring → dashboard
                                    └─→ Spark → Delta Bronze / Silver / Gold
  Separate source annotations or scenario reference journal → evaluation
```

## Where to start

- [Live demo and presentation guide](demo-kafka.md) — start Kafka and the dashboard, choose a replay clip, and run the integration tests.
- [Offline V1 pilot guide](logml-pilot.md) and [full benchmark report](../artifacts/logml/report.md) — reproduce and interpret the held-out results.
- [Active specification](../SPEC-v4.md) and [PFA report](rapport-pfa.md) — current scope and target architecture.
- [MLflow guide](mlflow-tracking.md) — local experiment tracking.
