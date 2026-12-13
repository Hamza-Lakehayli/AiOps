# Progress: V1 BGL running prototype

Branch: no Git repository (per V1 plan, no Git initialization) | Baseline: 9 logml tests passed; BGL profile and temporal windows already exist.

## Tasks

| Task | Status | Attempts | Commit | Note |
| --- | --- | --- | --- | --- |
| T0 | DONE | 1 | — | Checksum verified; 4,747,963 events, 348,460 labels, 113.65 GiB free; train/val/test artifacts aligned; 9 tests passed. |
| T1 | DONE | 3 | — | 3.31M embeddings written; real pinned snapshot; manifest hashes and all 384D matrix shapes verified; embedding tests pass. |
| T2 | DONE | 2 | — | Seeded 119,124-row sample; two persisted forests and validation-only thresholds; model hashes/sample/score row counts verified; 5 tests pass. |
| T3 | DONE | 1 | — | Test scored with validation-frozen thresholds; 1,137,729 CSV predictions; report verified; all 17 tests pass. |
| T4 | DONE | 1 | — | Resumable `run` command completed; final tests 19/19; report/CSV and manifests verified. |

## Requirement coverage

| Req | Tasks | Status | Evidence |
| --- | --- | --- | --- |
| R1 | T0 | MET | Profile matches BGL counts; labels separate; splits and window/candidate counts match. |
| R2 | T1 | MET | Real model revision pinned, 384D matrices and decision hashes verified. |
| R3 | T2, T3 | MET | Three variants trained/tuned on validation and compared on held-out BGL test. |
| R4 | T3, T4 | MET | Report, 1,137,729-row trace and pilot guide verified. |
| R5 | T0, T4 | MET | `python -m logml run --archive BGL.zip --out artifacts/logml --resume` completed; resume checks verified. |

## Deviations and assumptions

- Do not initialize Git: the V1 plan explicitly excludes Git initialization. Use this progress file to track task state; no per-task commits.
- Existing `logml` code and BGL profile/window artifacts were created before this V1 execution. They are treated as the designated starting state, not attributed to a V1 task.

## Blocked

- None.

## Log

- 2026-11-29 T0 DONE; archive SHA matches the plan; free output disk 113.65 GiB; 9 tests passed.
- 2026-11-29 T1 IN PROGRESS; note: validation/test windows may use preceding 30-minute event context, which is available at decision time; their local slice must include `[split_start-W, split_end)` while labels remain split-isolated.
- T1 recovery hypothesis (attempt 2): the failing fixture used 20 seconds between split boundaries while the implementation uses a 1,800-second observation window; update fixture timestamps to exercise the actual boundary.
- T1 recovery hypothesis (attempt 3): the encoder and inputs are valid; the 180-second harness limit terminated the process during the third split. Use the already cached pinned snapshot and a 900-second command limit.
- T2 recovery hypothesis (attempt 2): the first model fit completed but `_score_split` addressed a negative empty slice at the initial batch. Regression test fixed start/end indexing; 5/5 model tests pass.
- 2026-11-29 T2 DONE: manifest `status=trained`; 119,124 sampled train rows; both models hash/class verified; 177,524 validation scores; validation PR-AUC rule 0.0100, structured 0.0124, hybrid 0.0171. These are validation results only.
- 2026-11-29 T3 DONE: held-out test report; 379,243 windows, 1,592 episodes (155 eligible), 1,137,729 prediction rows; `pytest tests/logml -q` 17 passed.
- 2026-11-29 T4 IN PROGRESS; test performance shows hybrid PR-AUC 0.003392 < rule 0.009170, so V1 result is a valid negative generalization outcome, not an embedding win.
- 2026-11-29 T4 DONE: `run --resume` reused profile, windows, embeddings and frozen training; recreated and verified held-out report. `pytest tests/logml -q` 19 passed; CSV row count 1,137,729.

## Final report

- DONE: 5 tasks. BLOCKED: 0.
- Requirements R1–R5: MET.
- Deviations/assumptions: no Git was initialized because the V1 plan explicitly prohibits it; task state and evidence are recorded here. Two implementation issues (embedding shell timeout, validation batch offset) were fixed and covered by successful reruns/regression tests.
- Result interpretation: the HF hybrid did not outperform the severity rule on the chronological BGL test. This does not establish a crash predictor; BGL labels alert episodes, not server OOMs. Keep the negative generalization result in the demo/report.
- Run: `python -m pytest tests/logml -q` then `python -m logml run --archive BGL.zip --out artifacts/logml --resume`.
- Primary outputs: `artifacts/logml/report.md`, `artifacts/logml/report.json`, `artifacts/logml/predictions.csv`.
- 2026-11-29 T1 DONE: HF model encoded 3,309,014 windows; manifest contains model revision and per-split SHA-256; `EMBEDDING_ARTIFACTS_OK`, embedding tests 4/4.
- 2026-11-29 T2 IN PROGRESS; planning shared seed-42 negative sample and validation-only threshold freeze.
- T2 recovery hypothesis (attempt 2): `_score_split` uses `index - len(batch_x)` while `index` still points to the beginning of the current batch; the negative slice is empty at batch zero. Use `start=index`, assign `[start:start+batch_size]`, then advance index.
