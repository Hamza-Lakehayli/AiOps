# AiOps — incident detection and controlled prevention

**Production vision** · [Roadmap and acceptance criteria](docs/ROADMAP.md#production-priorities) · [Market findings and checkout experiment](docs/research/v93-market-findings.md) · [Original research brief](docs/research/competitive_research_architecture_improvement_brief.md)

`production-vision` is the branch for product work. The [PFA presentation on `main`](https://github.com/Hamza-Lakehayli/AiOps/tree/main) is based on [V9.3](docs/v93-storage.md). The [original V6 archive](https://github.com/Hamza-Lakehayli/AiOps/tree/PFA) remains on `PFA`. **[V9.3.1: unified application profiles](docs/v931-onboarding.md)** supports local drafts, explicit release mapping and a companion health probe.

## Start here — live monitoring

**[V9.6.1 · Keycloak sign-in](docs/v961-keycloak.md)** — set `KC_BOOTSTRAP_ADMIN_PASSWORD` locally, run `docker compose -p aiops961 -f infra/compose.v961.yml up -d --build`, then assign a viewer or operator role in Keycloak before opening http://127.0.0.1:18960/. The [standalone lab](docs/v96-delivery.md) is unauthenticated.

**[V9.4 · Offline evaluation](docs/v94-mlops.md)** — `python -m lab94 verify` reproduces 27 historical scorecards. Tracking and scheduling run independently from the console.

**[V9.3.3 · Coverage and isolated simulation](docs/v933-coverage.md)** — select **Applications → Couverture** to inspect missing evidence and test a declared operation without calling it.

With Python 3.13 and the root `requirements.txt` installed, run **`python -m ops86.server`** and open **[http://127.0.0.1:8790/](http://127.0.0.1:8790/)**. The first screen shows actual CPU, memory, disk, network and local probe metrics. Use **Ajouter une application** to monitor a running HTTP server or upload documentation and connect logs. For authenticated V7 shop integration start with `--shop`.

[Live console guide](docs/live-monitoring.md) · [V9.1 operator workflows](docs/v91-operator.md) · [Investigation screenshot](docs/evidence/v91-investigation.png)

**[V9.1.4 · Prevention reliability](docs/v914-reliability.md).** Three new paired queue trials completed all 630 purchases per arm: 133 late without reinforcement, zero late with a leased consumer. Both storage trials passed; the healthy control required no intervention. This limited lab check is separate from the original 60 pairs. [Live demonstration](docs/thesis-demo.md) · [Aggregate evidence](docs/evidence/v914-reliability.json).

**[Operator readiness](docs/operator-readiness-results.md)** · [Roadmap](docs/ROADMAP.md). Start offline with `python -m ops86.server` or use `python -m ops86.server --advisor nvidia` for assisted investigation. In **Incidents**, check up to five cases and ask « Ces incidents sont-ils liés ? ». Expansion and selection are independent. The latest paired FIFO qualification is **hold**; operational decisions never execute changes.

For optional NVIDIA inference, put `NVIDIA_API_KEY=` followed by your key in the Git-ignored `.env` beside `requirements.txt`. A non-empty process variable takes priority. Run `python -m ops8.nvidia check` for a local check or `python -m ops8.nvidia probe` to test connectivity. [Windows setup](docs/v8-investigation.md).

**V9.1.3 · [Where incident guidance comes from](docs/v91-operator.md#v913--origine-des-explications).** Inspect the recorded measurements, original procedure, local diagnosis and proposed preventive option separately. Optional model suggestions and fallbacks are labelled. [Plan](docs/plans/v913-guidance.md).

**V9.1.2 · [Incidents](http://127.0.0.1:8790/#incidents) and [model comparison](http://127.0.0.1:8790/#predictions//models).** Expand a row to follow detection through recovery. In Prévisions, compare the frozen V7 and V7.5 models on a common synthetic workload, separately from live signals and authenticated shop forecasts. [Plan](docs/plans/v912-incident-predictions.md) · [Screenshot](docs/evidence/v912-comparison.png).

**[V9 · Adaptive prevention](docs/v9-prevention.md)** · [Protocol](docs/plans/v9-adaptive-prevention.md) · [Paired results](docs/evidence/v9-reserve01.json) · [Audit](docs/evidence/v9-audit.json). Open [Prévention](http://127.0.0.1:8790/#prevention) for read-only capacity estimates and [Laboratoire](http://127.0.0.1:8790/#lab) for qualification results. Run `python -m lab9.demo` for the [isolated FIFO lab](http://127.0.0.1:8793/#prevention), where an operator can authorize a temporary consumer, stop it and inspect reconciled outcomes. Operational execution is disabled.

**[V8.8 · Autonomous investigation](docs/v88-investigation.md)** · [Plan](docs/plans/v88-autonomous-investigation.md) · [Replay](docs/evidence/v88-generalize02-replay.json). Inspect supporting and contrary evidence from five local specialists. Run `python -m lab88.demo --advisor nvidia` for [nested calls](http://127.0.0.1:8791/#incidents/catalog) and [competing explanations](http://127.0.0.1:8791/#incidents/processing). Omit the advisor flag for offline automatic investigation.

**V8.7.2 · Automatic investigations.** Incidents now includes ranked findings and follow-up questions. Prévisions keeps a history of ended projections. Prévention records human decisions on proposed plans without executing them. Use `python -m ops86.server --shop --advisor nvidia` for background advisor prioritization, or `python -m lab87.demo --advisor nvidia` to try the isolated [incident](http://127.0.0.1:8791/#incidents/catalog), [forecast](http://127.0.0.1:8791/#predictions/catalog) and [review](http://127.0.0.1:8791/#prevention/catalog) views.

**[V8.7 · onboarding and observed dependencies](docs/v87-generalization.md)** · [Study plan](docs/plans/v87-generalization.md) · [Results](docs/evidence/v87-generalize02.json). The live console accepts prose-assisted registration and scoped OTLP/HTTP JSON. Compare declared and observed calls, inspect measured SQL waits and separate persistent deviations from novelty. Run `python -m lab87.demo` for a temporary synthetic [service map](http://127.0.0.1:8791/#map/catalog).

**[Product roadmap: V7 → V10](docs/ROADMAP.md)** · Start with documentation, diagnose current telemetry locally, learn from verified experience, then qualify individual responses.

**[V8.6 independent infrastructure lab](docs/v86-transfer.md)** · [Protocol](docs/plans/v86-transfer.md) · [Evidence](docs/evidence/v86-transfer01.json). All 547 votes reconciled. Cold monitoring flagged the target first in three application tests and one auxiliary cache test. Learning added false signals in three of four brief controls without improving localization. **Shadow only.** With Docker Desktop running Linux containers, `python -m lab86.stack` exercises one real vote through the unmodified Docker Samples app, Redis, a .NET worker and PostgreSQL.

**[V8.5 continuous local learning](docs/v85-learning.md)** · [Plan](docs/plans/v85-continuous-learning.md) · [Evidence](docs/evidence/v85-learning01.json). Run `python -m lab85.demo` to watch a fresh monitor learn reviewed healthy ranges, flag a slowdown below a documented limit, match reviewed incidents and undo a label. **Shadow only:** the eight-hour contamination test passed, but benign drift and new log patterns produced too many false advisories. V8.4 remains the reference.

**[V8.4 zero-history pilot](docs/v84-zero-history.md)** · [Plan](docs/plans/v84-zero-history.md) · [Results](docs/evidence/v84-cold01.json) · [Learning and transfer](docs/plans/v85-learning-and-v86-transfer.md). Run `python -m lab84.demo` from the repository root. It starts with an empty workspace, compiles [service documentation](knowledge/cold-start/dispatch.md), then diagnoses a fresh local resource wait. No historical logs, training, prebuilt service map, Kafka, API key or network inference required. This separate CLI supports documented English/French patterns and normalized live JSON lines. Continuous learning is planned for V8.5.

**[V8.3 investigation dashboard](docs/v83-dashboard.md)** · [Plan](docs/plans/v83-dashboard.md) · [Screenshot](docs/evidence/v83-demo.png). Run `python -m ops83.server` and open [127.0.0.1:8785](http://127.0.0.1:8785/) to explore 12 synthetic incidents. Inspect citations, ask evidence-based questions, record a review or export Markdown. Use `--profile` for authenticated V7 shop records. Analysis starts locally; **Analyser** requests the selected advisor, NVIDIA by default.

**[V8.2 root cause investigation](docs/v82-investigation.md)** · [Plan](docs/plans/v82-investigation.md) · [Results](docs/evidence/v82-diagnosis01.json). Run `python -m lab82.demo --scenario pool --markdown` and compare with `--scenario ambiguous` or `--scenario authorization`. The investigator distinguishes a slow component from a supported mechanism, cites contradictory or missing observations, and abstains on unresolved conflicts. NVIDIA is the default; `--advisor off` runs locally without inference. Read-only assistance.

**[V8.1.1–V8.1.2 application documentation and topology](docs/v812-context.md)** · [Shop package](knowledge/shop/application.json) · [Validation](docs/evidence/v812-context01.json). Try `python -m lab812.demo --advisor off` to follow a slow checkout through correlated traces, retrieve cited passages and identify missing database evidence. Omit `--advisor off` to use NVIDIA or select `--advisor local` for Ollama.

**[V8.1 knowledge retrieval and incident memory](docs/v81-knowledge.md)** · [Plan](docs/plans/v81-knowledge.md) · [Evidence](docs/evidence/v81-knowledge01.json). Run `python -m lab81.evaluate demo` for an isolated example. NVIDIA Nemotron 3 Ultra is the default advisor; use `--advisor local` for Ollama or `--advisor off` for retrieval alone. Check `NVIDIA_API_KEY` without displaying it using `python -m ops8.nvidia check`.

**[V8.0 incident investigation](docs/v8-investigation.md)** · [Plan](docs/plans/v8-investigation.md). Run `python -m ops8.investigate` against a V7 shop profile with a recorded incident. V8.1 adds reviewed procedures and similar resolved cases. Use `--knowledge current` for retrospective review with newly approved guides.

**[V7.5.4 confidence and stable recovery](docs/v754-results.md)** · [Locked plan](docs/plans/v754-confidence.md) · [Verified evidence](docs/evidence/v754-stable01.json). Initial short warnings reached 96.77–97.35% precision and 98.96–100% recall across four simulated conditions. Staged recovery saved up to 24.45% of restricted recovery time, below the 30% target. **Shadow only.** After preparing the models and starting the shop, use `python -m ops754.shadow inspect --study stable01 --samples 12`.

**[V7.5.3 resilient monitoring](docs/v753-results.md)** · [Locked study](docs/plans/v753-resilience.md) · [Verified evidence](docs/evidence/v753-resilient01.json). During a three-minute telemetry blackout in the lab, the local queue probe warned 94.99 seconds before a fulfilment delay. Short-warning precision stayed below 90% in the simulations and adaptive recovery led to recurrences. **Shadow only.** After preparing the study and starting the shop, use `python -m ops753.shadow inspect --study resilient01 --samples 12`.

**[V7.5.2 adaptive alerts](docs/v752-results.md)** · [Locked plan](docs/plans/v752-adaptive-alerting.md) · [Verified evidence](docs/evidence/v752-adaptive01.json). The live shop trial produced a short warning 99.96 seconds before its fulfilment delay. With impaired data, short-warning recall fell to 58.54–62.50% on the two simulated regimes. **Shadow only.** Run `python -m ops752.shadow inspect --samples 12` after preparing the V7.5 model and starting the shop. The one- and three-minute signals are scored separately from the unchanged 5–10 minute forecast.

**[V7.5.1 alert quality](docs/v751-results.md)** · [Locked protocol](docs/plans/v751-alert-quality.md) · [Aggregate evidence](docs/evidence/v751-quality01.json). On 1,600 alternating workloads, repeat delay notifications fell from 314 to 123. The 36-minute shop test detected all three confirmed incidents, but missed the one early warning opportunity. **Shadow only:** after preparing the V7.5 model, use `python -m ops751.shadow inspect --samples 12` against the local shop. The command does not page operators or authorize actions.

**[V7.5 reliability study](docs/v75-results.md)** · [Execution plan](docs/plans/v75-reliability.md) · [Aggregate data](docs/evidence/v75-reliability01.json). Forecasting improved on matched simulated workloads, but incident notifications exceeded the operator budget. Decision: **hold**. V7.5 runs separately in read-only shadow mode; it does not replace the live V7 model or issue control permits.

The [V7 product specification](SPEC-v7.md) and [implementation plan](docs/plans/v7-incident-platform.md) build on the verified [academic V6 snapshot](https://github.com/Hamza-Lakehayli/AiOps/tree/PFA). V7 targets a separate reference shop and a reusable telemetry platform; its acceptance criteria are engineering targets, not production results.

## V7 — Run the shop and operations console

See the [operations guide](docs/v7-operations.md), [application integration contract](docs/v7-integration.md) and [checkout example](docs/v7-observe.md). With Python 3.13, Docker Desktop and an activated virtual environment:

```cmd
python -m pip install -r requirements.txt
python -m ops7.profile init
docker compose -p ops7-lab -f infra/compose.ops7.yml up -d --wait kafka
python -m ops7.stream verify
python -m lab7.stack smoke
python -m lab7.stack up
```

The smoke test runs the gateway, order service, simulated payments, worker, independent report renderer, telemetry API and Kafka relay. It checks 100 unique accepted orders, ten idempotent retries and one intentional decline. Use `python -m lab7.stack up` for continuous observation, `python -m lab7.stack status` to inspect the local services and `python -m lab7.stack down` to stop them.

Open [the local console](http://127.0.0.1:8770/). Run `python -c "from ops7.profile import load_profile; print(load_profile().private)"` to locate the private credential directory, then use the key in `viewer` for read-only access. Local credentials and mutable databases are not in Git. Fresh installations can monitor without a trained model. Offline pilot results did **not** qualify automated intervention.

## Academic baseline

The following instructions run the V6 baseline for log monitoring, early warning and the isolated FIFO experiment.

## Run the prevention lab

Use Python 3.13 and a Windows CMD terminal at the repository root:

```cmd
py -3.13 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
set LOGML_DEMO_QWEN=0
set LOGML_DEMO_DELTA_EXPORT=artifacts/logml/lakehouse/bgl-verification
python -m uvicorn logml_demo.api:app --host 127.0.0.1 --port 8765
```

Open [the prevention laboratory](http://127.0.0.1:8765/#prevention). No broker or language model is needed for this lab. Choose **Blocage observé** and **Simuler la paire**. After playback, inspect minute 28. The diagnostic threshold was crossed but interventions stayed disabled. The two **Test** options are recorded, scripted mechanics checks.

![Paired queue comparison](artifacts/v6/lab-refusal.png)

## Replay BGL

Start Docker Desktop and run `docker compose -p bgl-demo -f infra/compose.kafka-demo.yml up -d --wait kafka`. In the [dashboard](http://127.0.0.1:8765/), choose **Export Delta — BGL**, then **Surveiller BGL**. This checkout includes the verified 35-event export, frozen models and selected evaluation reports. The full SQLite research database, prediction CSV, raw data, large intermediate arrays and V5 corpus are local research inputs, not part of Git. SQLite replay and full research checks require the original data. See [the setup guide](docs/demo-kafka.md) for the full distribution and [BGL preparation](docs/logml-pilot.md) for training. Use the single root `requirements.txt` in place of older split requirements files mentioned in historical documents.

## Results and limitations

- The severity rule remains the BGL reference. The direct Qwen variant warrants independent evaluation.
- The worker detector exceeded its alert budget on shifted workloads. All five strategies remained in observation mode over 480 paired workloads. **Preventive benefit was not established.**
- [Evidence index](artifacts/v6/index.md) · [Paired study](docs/prevention-results.md) · [French report (PDF)](Rapport%20PFA%20-%20V6.pdf) · [Editable report](Rapport%20PFA%20-%20V6.docx)

Run `python -m pytest -q tests/logml tests/logml_demo tests/lakehouse -rs` for the regression suite. Tests requiring full research inputs or external services are identified separately.
