# V6 execution record

Desktop copy without Git. Local checkpoints follow the [three-phase plan](v6-detection-prevention.md). Evidence under `artifacts/v6/`. Dates use local machine time.

| Task | State | Attempts | Checkpoint / evidence |
|---|---|---:|---|
| T0 | DONE | 1 | 13 Dec. Windows 10, Python 3.13.0, i5-8350U/UHD 620, no CUDA; sklearn 1.9.1, numpy 2.4.4, torch 2.15, sentence-transformers 6.2.0, langchain-ollama 1.2.0, langgraph 1.2.24, FastAPI 0.141.1, confluent-kafka 2.12.2. Kafka healthy after Desktop startup; Ollama 0.40.3 Qwen3.5:4b installed. Default pytest 110 passed, 8 opt-ins skipped in 37.72 s. JS syntax OK. V3 audit: 379,243 aligned, 78 covered. V5 seal verified. |
| T1 | DONE | 1 | `pytest tests/logml/test_detection_audit.py` 2 passed; `python -m logml.detection_audit audit --out artifacts/v6/audit` verifies 23/78, 54/64, 120/139. Shared atomic publishing in `logml/v6_evidence.py`. |
| T2 | DONE | 1 | Reproduced stale mode. After fix 21 API/timing tests pass, JS valid, Chromium in clean context after resync at both widths: 35/773, 6/6 columns, 9 unique references. Comparison restored 12 cells and 773 scores (`artifacts/v6/detection.png`). |
| T4 | DONE | 1 | `rehearsal/report.json` run 9a8016bab33f4c59910eaf69985c7251: 35/773, 33 windows, 10 valid, 23 unknown-ID rejections, 33 expired, 0 cancelled. 287.544 s Kafka, 2122.946 s drain. `publication-audit` joins all 8 warnings: 3 late, 5 unmatched. Changes to api.py after launch require a fresh folder for a new trial. |
| T3 | DONE | 1 | 15 tests; 24 matching hashes × 3 real arms, 5 intact days, valid 10/24, 24/24, 24/24. Direct only nominated for independent replication; 4/5 case-control negatives warned. `qwen/report.json`. |
| T5 | DONE | 1 | Broker OK; real transport 5 passed. Browser full (controlled inference) post-Kafka reload, stop with 32 pending, restart monitor 35/773, Qwen disabled. Missing model/offline fixtures unavailable. Live numeric demo verified, real Qwen expired. |
| T6 | DONE | 1 | `python -m logml.bgl_signal profile --out artifacts/v6/bgl-profile` and unit test passed. Validation: 533/623 no prior signal; coverage 43/90/206. |
| T7 | DONE | 1 | 2 tests passed, 2,751,557 training rows; verified reload; extended threshold 0.028028607571692763. |
| T8 | DONE | 1 | Disjoint band, unit fixture passed. 374,326 eligible rows; retain_rule 24/80 vs extended 7/80. CPU measurements under load, no speed comparison. |
| T9 | DONE | 1 | 3 simulator checks pass: all pilot families match original, 1164 + 480 independent seeds, FIFO, 119/120 s. |
| T10 | DONE | 1 | Both detector checks passed: availability, gaps, reload, corruption, class guards, online parity. T5 real Kafka 5 passed in 382.76 s; Delta and synthetic browser verification passed. |
| T11 | DONE | 1 | 2 tests passed; freeze verified 756 development tapes; logistic 0.5920154164747589, 6/130, 11 non-useful in 324 h. |
| T12 | DONE | 1 | 6 passed. `worker-test/eligibility.json`: observe_only. Shift 8/180 h exceeds 1/day; main gain CI wholly negative. |
| T13 | DONE | 1 | 2 checks passed: typed evidence, stale and cross-instance abstention, bounded review and release. |
| T14 | DONE | 2 | 4 passed including duplicate after a rejected start, cancellation and reason whitelist. |
| T15 | DONE | 1 | 8 loop/policy tests passed; unavailable reserve consumed 300 s for no change. Successful scripted case, spontaneous recovery and cancellation verified. |
| T16 | DONE | 1 | 2 tests passed including four pairs, interrupted vs early, lost-job refusal. |
| T17 | DONE | 1 | Negative schema tests passed. `advisor/report.json`: 8/8 real replies in 60 s, all 8 invalid action/reason pairs, 0 usable recommendations. No detector alert in this panel. |
| T18 | DONE | 1 | 2 checks; 480 × 5, not_eligible, zero actions. Reuse digest 254352015d20770ae2a3973ea621afa4a553669303fd87fa37444973dd6970c0. Hand check 00bd435a: 779/779 per arm, 311 s stalled, 127051 job-s. |
| T19 | DONE | 1 | 11 API checks passed. Sealed summary and fresh replay verified. |
| T20 | DONE | 1 | JS syntax, Chromium 360/1280, keyboard start and scrubbing, reload/stop/restart, both recorded traces (300 s, 0 vs 1 stalls), return, disabled case observed before publication. Captures `lab-refusal.png`, `lab-mobile.png`. |
| T21 | DONE | 2 | Matched 23-page V5 Word/PDF and retained author edits. Fixed 3 layout overruns in first export. Final 26-page Word/PDF with both Qwen studies and updated fields verified. Fresh T18 replay identical except `wall.json`. Extracted archive: 109 matching code files, pip check OK, JS valid, 5 real Kafka tests in 352.81 s; Chromium 360/1280 reload 35/773 and 6/9 cells/references, both recorded cases and fresh replay with cancellation; no console errors. |

Baseline SHA-256, in the T0 plan order:

```
956ae7c6c55f34bd70d92bf9fcfa36cbb31114e7570b5b71288d929c7ade5985
9b1947ba4d85a48328d78f97ae15b7a07610509ad44fbbbb9a6de0119160b0ea
389d6a291c15888b89ab2d0112754507eb4bfc0b2ea77d7d1d211ca6b5da09b3
acb42b5f9f2b1f473241df1f962b90944646ca88369d6d7d5da4f181e6cd8d83
14adb78f3c0a4a5b77077b673637f13bfdcc59e1e399775741a2ccce1bab97c5
a90a5197f8ed376e0828a762c8c43b4ec64c19ede44dd3ba06c5c3869717ff22
bdae5844c511b0f8b2b5d027de446d94d6c681de91c63e185d8f1a2880a938f1
a18c283b18f4f0692cf1ae53458ca928a1df701502acc5f1f77041e59e26069d
```

Coverage: R1–R5 and R7 verified; R6 paired design and enforcement verified, preventive benefit not established. Full regression 153 passed, 8 opt-in skips. T0 frozen inputs and 13 V6 evidence seals rechecked OK.

## Reproduction and scope

- Commands: [CMD guide](../demo-kafka.md), [detection](../detection-readiness.md), [worker](../worker-v6-results.md), [intervention](../prevention-results.md). All V6 data are local; no Git, no change to V1–V5 evidence. Chronology and acceptance criteria are in the three linked phase files.
- `python -m pytest -q tests/logml tests/logml_demo tests/lakehouse -rs`, `node --check logml_demo/static/demo.js`, `python -m logml.early_warning_data audit --split test`, `python -m logml_demo.broker probe --bootstrap 127.0.0.1:29092`. Real Kafka: `LOGML_DEMO_REAL_KAFKA=1` only in the test shell, `python -m pytest -q tests/logml_demo/test_demo_e2e.py tests/logml_demo/test_kafka_integration.py`.
- Scripted actuator traces: set `V6_RECORD_FIXTURES=1` for `python -m pytest -q tests/logml/test_prevention_loop.py` only. No runtime authorization switch. Fresh protocol rebuild used `--out artifacts/v6/prevention-rebuild`; summary, examples, ledger, pairs and input metadata match the first study exactly.
- Shared-CPU timings are descriptive. No fresh Spark/MinIO or GPU performance measurement. The isolated environment uses Python 3.13 and `requirements.txt` on this same Windows machine, not a second physical PC. School and author details come from the supplied Word document; administrative validation and the host organization paragraph require the authors.
- Extracted package: 153 passed, 8 opt-ins skipped (40.92 s). Kafka 5/5 separately (352.81 s). Word and PDF reopened: 26 pages, ordered figures 1–11 and tables 1–9, updated TOC and lists. `Rapport PFA - V6.docx` and `.pdf` issued separately from the V5 master. Generated source and package helpers: `%LOCALAPPDATA%\Temp\opencode\v6-word.py` and `v6-package.py`.

## Final report — 13 December 2026

22 tasks completed, 0 blocked. The acceptance contract permits negative results. The following decisions apply to this study only.

| Requirement | Result | Evidence |
|---|---|---|
| R1 | Verified, including post-refresh mode and source switching | [Detection](../detection-readiness.md) |
| R2 | Verified replication, retain the rule | [BGL](../bgl-v6-results.md) |
| R3 | Verified actual CPU inference and delivery, no live promotion | [Role experiment](../qwen-role-audit.md) |
| R4 | Verified negative qualification, no threshold changes | [Worker](../worker-v6-results.md) |
| R5 | Verified deterministic agent and separate shadow planner, no accepted LLM advice | [Advisor](../prevention-advisor.md) |
| R6 | Enforcement and job accounting verified; efficacy **not tested** because all arms were blocked | [Paired study](../prevention-results.md) |
| R7 | Verified local UI, archive rehearsal, documents and reproducibility | [Walkthrough](../demo-kafka.md) · [index](../../artifacts/v6/index.md) |

Deliverable: `PFA-V6-demo.zip` includes both report formats and the data needed for the presentation. The full training corpus remains in the research workspace. The historical service rehearsal predates the addition of the separate lab routes; its sealed code differs only in `api.py`. Comparing all Qwen warnings required a separate read-only join because the multi-model summary retains only the last 50 rows. No simulated test output was substituted for real inference.
