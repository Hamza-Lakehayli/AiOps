# V8.4 — Documentation-first monitoring and cold-start investigation
Type: FEATURE
Executor: run with the `run-plan` skill. Progress file: docs/plans/v84-zero-history.progress.md (kept out of git)

## Requirements
| ID | Requirement | Acceptance check | Source |
|---|---|---|---|
| R1 | Documentation-only onboarding, no prebuilt manifest or historical logs | `python -m lab84.demo` starts empty and finds the service chain | user |
| R2 | Extract service versions, dependencies, codes, runbook checks and objective provenance | `python -m pytest -q tests/v84/test_extract.py` passes | user |
| R3 | Generate non-executable checks and list telemetry gaps | `python -m pytest -q tests/v84/test_policy.py` passes | user |
| R4 | Investigate current logs with no warm-up dataset, optional metrics and causal evidence | `python -m pytest -q tests/v84/test_stream.py` passes | user |
| R5 | Local processing, no model dependency, no raw log persistence, refuse stale or mismatched scope/version | `python -m pytest -q tests/v84` passes including isolation tests | user |
| R6 | Evaluate separately from learning and historical shop benchmarks | `python -m lab84.evaluate` reports attributable cases, controls and evidence integrity | derived: prevent leakage |
| R7 | Document operation and publish roadmap, plans and decision on main | `git diff --check 3061e21..HEAD` clean, links resolve | user |

Interpretation: implement the entire V8.4 family (8.4.1–3). A local Python CLI
uses ordinary documented statements and a normalized JSON-lines stream; no
application training dataset, provider account, hand-built service graph or V7
profile. Fully autonomous parsing of arbitrary prose, adaptive learning and
external infrastructure qualification are separate research milestones.

## Goal and done-when
A new application can start locally from documents, inspect its generated
configuration, then attach a live stream and receive cited, read-only explanations
or explicit unknowns. Demonstrate at least two distinct applications.

## Context and decisions already made
Python 3.13, root requirements. `ops811/sources.py::extract`, `ops812/graph.py::validate`
and `paths` are reusable. `ops811/library.py` requires a manifest; `ops8/investigate.py`,
`ops82/probes.py`, `ops83/server.py` assume V7 checkout state. Keep those sealed
paths intact. Use `ops84`, `lab84`, `tests/v84`, `knowledge/cold-start` and docs.
No provider calls, network downloads, command execution from documents or model
updates. A hidden treatment is never an engine feature. No synthetic data as training.

## Tasks
### T0: Freeze baseline and roadmap
- Implements: R7; Depends on: none; Risk: low.
- Files: `docs/ROADMAP.md`, `docs/plans/v85-learning-and-v86-transfer.md`, `.gitignore`.
- Do: start on `plan/v84-zero-history` at clean `3061e21`, align release sequence and ignore outputs.
- Check: `python -m pytest -q tests/v811 tests/v812 tests/v82 tests/v83` → 21 passing.
- Commit: `V8.4: Lock zero-history onboarding, local learning and transfer plans`.

### T1: Extract documented expectations (V8.4.1)
- Implements: R1,R2; Depends on: T0; Risk: high.
- Files: `ops84/extract.py`, `knowledge/cold-start/dispatch.md`, `tests/v84/test_extract.py`.
- Do: parse bounded English/French service and dependency statements, objectives,
  log signatures and follow-ups. Accept text and existing extractors, plus optional
  Compose service/version/dependency hints. Emit digest-addressed source locators,
  conflicts and gaps. Never infer undocumented numbers.
- Pattern: `ops811.sources.extract`, `ops812.graph.validate`.
- Check: `python -m pytest -q tests/v84/test_extract.py` → green.
- Fallback: restrict unsupported sentences to explicit headings and field/value lines; report gaps.
- Commit: `V8.4.1: Extract cited application knowledge from local documentation`.

### T2: Compile a scoped monitoring contract (V8.4.2)
- Implements: R1,R3,R5; Depends on: T1; Risk: high.
- Files: `ops84/policy.py`, `tests/v84/test_policy.py`, `knowledge/cold-start/renderer.md`.
- Do: validate typed links, normalize stated units, generate checks and required
  fields. Persist a local checksum-bound immutable revision; enforce namespace and
  release on load. Block unsafe conflicts and surface missing instruments.
- Pattern: `ops811.library.unpack`. Fallback: immutable content-addressed JSON instead of a database.
- Check: `python -m pytest -q tests/v84/test_policy.py` → green.
- Commit: `V8.4.2: Compile local monitoring checks and instrumentation gaps`.

### T3: Connect and explain fresh signals (V8.4.3)
- Implements: R4,R5; Depends on: T2; Risk: high.
- Files: `ops84/stream.py`, `ops84/__main__.py`, `tests/v84/test_stream.py`.
- Do: support `python -m ops84 onboard`, `inspect`, `watch` over stdin or file
  tail, bounded deduplicated windows, event-time and availability checks, document
  and observation IDs, competing explanations, missing coverage, contradictory
  signals, abstention, no actions. Ignore prior file contents. Do not store lines.
- Pattern: `ops82.probes.supplemental`. Fallback: incremental bounded deque with explicit freshness rejection.
- Check: `python -m pytest -q tests/v84/test_stream.py` → green.
- Commit: `V8.4.3: Diagnose scoped live logs without historical application state`.

### T4: Run a zero-history comparison
- Implements: R1,R4,R5,R6; Depends on: T3; Risk: high.
- Files: `lab84/demo.py`, `lab84/evaluate.py`, `tests/v84/test_evaluation.py`.
- Do: use temporary empty workspaces and independent injected effects on two
  non-shop application contracts. Evaluate 20 replicates each of resource pressure,
  slow dependency, worker backlog, healthy, insufficient and conflicting observations
  (seeds 8,400,000+). Score first-incident localization, mechanism, abstention,
  citation validity, delay and no authority. Exercise real stdin separately.
- Pattern: `lab82.evaluate.summarize`. Fallback: local piped subprocess and deterministic clock for timing boundaries.
- Check: `python -m lab84.evaluate` → 120 outcomes, no unauthorized actions or invalid references.
- Commit: `V8.4: Measure first-incident diagnosis and control abstentions`.

### T5: Publish verification and French operator guide
- Implements: R6,R7; Depends on: T4; Risk: low.
- Files: `docs/v84-zero-history.md`, `docs/evidence/v84-cold01.json`, `README.md`.
- Do: publish aggregate results, examples, limitations, CMD procedure, branch verification.
- Check: `python -m pytest -q tests/v84 tests/v83 tests/v82 tests/v812 tests/v811 tests/v81 tests/v8 tests/v754 tests/v7` → green.
- Commit: `V8.4: Publish zero-history operation, evidence and decision`.

## Easy-to-miss
Documented limits alone never prove a current breach. A log from another version
must not confirm a cause. Shared dependencies are potential impact only. No
claims of field accuracy, cold-start forecasting or automatic prevention.

## Final verification and traceability
R1 T1,T2,T4 demo; R2 T1 extraction; R3 T2 policy; R4–5 T3,T4 stream and
isolation; R6 T4,T5 evidence; R7 T0,T5. Run T5 and `git diff --check`.
Fast-forward `main` from the plan branch, push `origin main`, verify `git ls-remote
origin refs/heads/main refs/heads/PFA` with PFA at `071a43e`. Do not rewrite prior plans.
