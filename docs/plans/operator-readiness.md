# Operator readiness: earlier warnings, one incident workspace, verified prevention

Type: FEATURE (with reproduced correctness fixes)

Executor: run with the `run-plan` skill. Progress file: `docs/plans/operator-readiness.progress.md` (kept out of git).

Baseline: `9ce1ddf` · [Review and reproductions](../operator-readiness-review.md)

## Goal and done-when

A person can see what changed, select incidents, and ask one evidence-backed question without losing the queue. The monitor distinguishes a watch, a confirmed problem, a reviewed proposal, an attempted action and a verified outcome. A long non-repeating BGL run tests history at scale. A separate live thesis trial must show a real unprotected application process fail and a matched protected process continue serving correct work across multiple failure types. The result may legitimately be **hold**.

Execute in order, one working commit per task. Use this file as the index; task numbers and dependencies are global:

1. [T0–T8 · Reliable signals and decisions](operator-readiness-1.md)
2. [T9, T9a, T10–T17 · Nemotron and the incident workspace](operator-readiness-2.md)
3. [T18–T22 · Measured prevention and release checks](operator-readiness-3.md)
4. [T23–T28 · Continuous historical BGL replay](operator-readiness-4.md)
5. [T29–T36 · Live thesis demonstration and independent verification](operator-readiness-5.md)

## Requirements and traceability

| ID | Requirement | Acceptance check | Source | Tasks |
|---|---|---|---|---|
| R1 | Confirm a specific problem with fresh evidence; show symptom changes and recovery. | `python -m pytest -q tests/readiness/test_signals.py` → mixed, stale, switched, recovered and restarted sequences pass. | User: detection | T0–T2 |
| R2 | Make probe errors and rolling thresholds understandable. | Same suite plus T3 browser check → failed checks, 5xx and denominator agree. | Derived: 404/0% mismatch | T3 |
| R3 | Forecast the documented boundary and suppress unsupported trend claims. | `python -m pytest -q tests/readiness/test_forecasts.py` → comparator, distinct times, reversal, steady rise and gap tested. | User: early warning | T4–T5 |
| R4 | Measure advance notice, misses, false warnings and operating coverage. | `python -m lab_readiness.evaluate` → replay report with held-out results and unscorable windows. | Derived: no generic live accuracy estimate | T6, T22 |
| R5 | Prevent stale recommendations and approvals. | `python -m pytest -q tests/readiness/test_freshness.py` → newer contradictory evidence blocks review and withdraws reserve. | User: prevention | T7–T8 |
| R6 | Use NVIDIA Nemotron for assisted work, with auditable local fallback. | `python -m pytest -q tests/readiness/test_advisor.py` plus T11 synthetic probe → separate ranking/wording results and timings. | User | T9, T9a, T11, T12, T16 |
| R7 | Ask about one or several checked incidents, with evidence scoped to each. | `python -m pytest -q tests/readiness/test_compare.py` and T17 browser checks → linked and unrelated comparisons, no history leakage. | User | T10–T11, T15–T17 |
| R8 | Keep the overview content; title activities with the action or outcome. | T12 → four distinct event titles for a single source and a visible imminent risk during another incident. | User | T12 |
| R9 | Simplify navigation and let the operator collapse the desktop rail. | T13 → four primary destinations, reachable secondary routes, persistent rail and working phone drawer. | User | T13 |
| R10 | Keep evidence, list, selection and agent on the Incidents page. | T14–T17 → no intermediate page, deep links work, focus/drafts survive refresh and filtering. | User | T14–T17 |
| R11 | Prove one preventive response end to end before considering live autonomy. | `python -m lab_readiness.trial --verify` → attributable decisions, bounded action, rollback, independent receipts and comparison report. | User: solve before failure; derived: qualification needed | T18–T21 |
| R12 | Preserve offline operation, privacy, access boundaries and existing functionality. | T22 → regression suite passes, skips reported, lab isolated and decisions remain non-executing on 8790. | Derived: existing product guarantees | T0, T9, T9a, T10–T11, T17–T22 |
| R13 | Replay a substantial contiguous BGL interval without automatically repeating it. | T28 → 482,331 unique logs once, correct boundaries, durable continuation after interruption, explicit rewind only. | User | T23–T28 |
| R14 | Evaluate replay without mixing locations, leaking labels or treating alerts as crashes. | T28 → per-location parity and cohort-only metrics, distinct from whole-stream throughput. | Derived: thesis validity | T23–T25, T28 |
| R15 | Demonstrate live, automatic prevention of genuine application crashes in more than one failure family. | T35–T36 → two distinct observed baseline process failures with independently confirmed benefit on fresh matched runs, plus a non-crash degradation. | User | T29–T33, T35–T36 |
| R16 | Test controls, misses and transfer to an independently built application. | T34–T36 → fresh workloads, repeated results, uncertainty and limitations; no false prevention credits. | Derived: test adequacy | T29, T33–T36 |
| R17 | Present a fresh live experiment, not saved responses or prerecorded outcomes. | T36 → jury-selected seed, monitored actual requests, timeline, evidence and current run identity visible from an empty session. | User | T27, T29–T33, T35–T36 |

## Context and decisions already made

- Python 3.13, existing `requirements.txt`, `ops86.server`, plain JS and CSS in `ops86/static`, `Monitor` + SQLite. Tests go under `tests/readiness/`; use `tmp_path` and `collect=False`. Follow `lab91` for a new namespace package `lab_readiness/`. No infrastructure or framework migration. Keep the [delivery roadmap](v92-platform.md) independent of this work.
- “Crash” means independently observed unexpected process termination, corroborated by loss of service. A threshold crossing, queue delay, timeout, restart or stale monitor is not a crash. Measure the lead to each outcome separately. A successful restart is recovery, not prevention.
- Default assisted launch: `python -m ops86.server --advisor nvidia` with optional `--shop`. Keep explicit `off` and `local` modes. No implicit paid/network calls at offline startup. Use `ops8.nvidia.MODEL`; validate local facts separately from generated suggestions.
- One live console workspace is the selection boundary. Support cross-app side-by-side comparisons of explicitly checked local records. Only infer a relationship within the same scoped application with verified linkage. Separate authenticated Shop data and sandbox decisions. Group answers are ephemeral.
- Freeze existing study inputs, reports and seals. Use new temporary workspaces, never `artifacts/live` for writes during verification. Add no general execution endpoint. Phase 3 qualifies queue mechanics. Phase 5 permits only fixed, bounded responses in disposable application instances created by that experiment. Existing qualifications do not authorize action on the user's running services.

## Execution conventions

Use PowerShell from the repo root, one command per invocation. Phase files inherit requirements, decisions and scope here. Track checks, failures and exact environment in the progress file. If a dependency is blocked, continue independent tasks. Mark unavailable external checks unverified; never replace a result with a simulated pass. Keep tests with the code implementing their assertions. Commit only named files. No enrollment of running services or changes to the user's launch processes.

## Final verification

T22 is the software checkpoint. T28 is the data replay checkpoint. T36 is the final thesis readiness decision. Require R1–R17 checks, distinguishing software correctness, historical prediction quality and live intervention benefit. A failed qualification is a valid research outcome, not permission to retune on the test partition.

## Out of scope

Unrestricted shell actions, restarts of customer systems, changing authentication or broker architecture, retraining the sealed models, treating model responses as telemetry, and enabling automatic production intervention.
