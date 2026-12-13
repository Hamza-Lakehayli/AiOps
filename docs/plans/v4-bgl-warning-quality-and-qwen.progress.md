# Progress: BGL warning quality and local Qwen

Local workspace; no Git repository (T0 directs not to initialize).

| Task | Status | Attempts | Evidence |
| --- | --- | --- | --- |
| T0 | DONE | 1 | 48 passed, 2 Kafka opt-in skips; real broker round trip passed. Python 3.13, Ollama 0.40.3 with local 4B. |
| T1 | DONE | 1 | 35 lines, 12 FATAL (9 marked), 9 episodes, 5 requests (3 repeated), 0 actionable; 902 unmatched retrospective warnings reused evidence. |
| T2 | DONE | 1 | Policy tests passed. 15-min selected on validation: 1,026/2 vs 2,970/2 emissions/actionable. Retrospective: 477/16 vs 1,370/23. New-evidence validation 562/0. |
| T3 | DONE | 1 | Causal-input and gate tests pass. |
| T4 | DONE | 1 | Real Qwen3.5:4B structured smoke: 10/10 valid, median 68.2 s, p95 80.6 s. Ollama reported 100% CPU, 4096 context. |
| T5 | DONE | 1 | 56/56 real paired decisions in 3,195 s; 14 valid, 42 rejected by evidence validation, no transport errors/timeouts. Baselines, gate coverage, and both panel types recorded. |
| T6 | DONE | 1 | Worker concurrency tests verify coalescing, expiration, typed state and rejection of output after stop. |
| T6A | DONE | 1 | API tests cover both modes, empty start, invalid payload, full-mode degradation, numeric parity, and a models-only run that never initializes Qwen. |
| T7 | DONE | 1 | Real Kafka replay in Chrome at 360 px: 35/35 lines, 12 critical logs, 9 annotated alarms, five review emissions, grouped as four (three repeats) plus one. No console errors or warnings. |
| T8 | DONE | 1 | Both controls and mode recovery verified in Chrome on real replays; fixtures exercised stale and unavailable states at 360 px. |
| T9 | DONE | 1 | Real Kafka suite: 61 passed. Latest ordinary suite: 61 passed, 2 opt-in skips. Both Chrome replay modes completed; slower real replay verified an on-time Qwen result. Analysis and RTX 4060 commands documented. |

| Requirement | Status | Evidence |
| --- | --- | --- |
| R1 | MET | Full audit and the 35-line Chrome replay agree on counts and grouping. |
| R2 | MET | Full validation/test table, baseline retained, repeated reviews grouped with counts preserved. |
| R3 | MET | Causal/graph tests, ten valid local 4B responses and sealed model/prompt provenance. |
| R4 | MET | Sealed paired comparison completed; 56/56 attempted, 14 valid. Neither complete panel had covered episodes; invalid controls cannot establish specificity. |
| R5 | MET | Real Kafka + local Qwen: one valid but late default result (54.3 s), and one valid and timely result (42.5 s) on the slower progression clip. Refresh, stop/restart, unavailable state, and obsolete result handling verified. |
| R6 | MET | CPU comparison and live timings recorded; RTX 4060 procedure supplied. GPU performance remains unmeasured on this host. |
| R7 | MET | Each Chrome replay consumed 35 logs and scored 773 numeric ticks with parity within `1e-6`. Models-only had no Qwen worker; full mode used the matching local digest. Both stopped and restarted. |

Baseline SHA-256 (lowercase): V1 `9b1947ba4d85a48328d78f97ae15b7a07610509ad44fbbbb9a6de0119160b0ea`, V3 `389d6a291c15888b89ab2d0112754507eb4bfc0b2ea77d7d1d211ca6b5da09b3`, splits `ec3a99f45bcef7d65ef70214c94f15f7414f238f4b479e338256246a98096c46`, test decisions `94fde4a5f83f9a968f5dab91d717cbbe68fb49b1ea27305e203df964ffa5eb9f`, test episodes `1b45f161f08acc83bc660160810dc864d5c581fdbdea6ab424da3c18e17cd3e4`, scenario `a18c283b18f4f0692cf1ae53458ca928a1df701502acc5f1f77041e59e26069d`.

Audit clarification: the last two reviews have incomplete 10-minute horizons within the clip. Neither has an observed onset, but both are censored for clip false-warning classification.

Unattended jobs (PowerShell process IDs): smoke 17748; benchmark 11788 waits for smoke, then runs the checkpointed four-hour comparison; Chrome verification 10212 waits for benchmark and checks both real modes, including a slower fallback if required. Replay code and fixture tests were prepared during offline inference, without starting a real full-mode run before the offline outcome. See `artifacts/logml/v4-warning-quality/` for generated evidence.

## Final report

11 tasks done, zero blocked; R1–R7 met. The dedicated broker and local `qwen3.5:4b` were used for the two-mode Chrome verification. The default full run coalesced 90 of 97 scheduled windows; none of the five executed responses finished before its replay deadline. The separately slowed clip verified a timely response. See `artifacts/logml/v4-warning-quality/live-verification.json` for replay evidence and `qwen-comparison.{json,md}` for paired evidence. The severe-log rule retains its five-minute cooldown; the validation-selected alternative did not preserve retrospective actionable coverage. Given 14/56 valid offline results, Qwen stays experimental. Run instructions and measured outcomes are in [the results report](../bgl-qwen-warning-results.md) and [the demo guide](../demo-kafka.md). Verified preview: <http://127.0.0.1:8767/>.
