# Progress: V3 BGL early-warning prediction

No Git repository; checkpoints are recorded here. Baseline: 37 passed, 2 Kafka opt-in skips.

| Task | Status | Attempts | Evidence |
| --- | --- | --- | --- |
| T0 | DONE | 1 | `artifacts/logml/bgl.sqlite`, `splits.json`, all three `decisions` and `episodes` JSONL files, and V1 model/windows/evaluation manifests present. No independently labelled application runs found. |
| T1 | DONE | 1 | 2 tests; validation audit aligned 177,524 keys, excluded 220 active-episode decisions, found 689 positives and 90 covered episodes across 63 locations. |
| T2 | DONE | 1 | 3 tests cover lead/cooldown boundaries, explicit disabled policy, and paired bootstrap. |
| T3 | DONE | 1 | Frozen on 2,751,557 train and 177,304 validation decisions. Retrospective test: 379,241 keys, recent-count candidate 3/78 versus rule 23/78, decision `keep_rule`. Results and warning trace written; freeze tests passed. |
| T4 | DONE | 1 | CLI emitted 773 fresh scores through the closing tick; all 773 shared batch/replay ticks matched within 1e-6. Fixture denies label and saved-score reads and proves future-log invariance. |
| T5 | DONE | 1 | Results document records `APPLICATION_FAILURE_DATA_NOT_READY` and independent evidence, split, lead time, and matched intervention requirements. |

## Final report

- Six tasks complete. R1–R4 met; actual application failure data remains a separate readiness gate.
- Fresh verification: 46 tests passed, two existing Kafka opt-in tests skipped. The V3 replay check used SQLite; this milestone did not change or rerun the Kafka dashboard.
- Real-data validation audit: 177,524 keys matched, 220 in-episode exclusions, 689 positives, and 90 covered episodes. Real retrospective run: 23/78 actionable episodes for the rule, 3/78 for the validation-selected model, decision `keep_rule`. Warning trace counts and frozen manifest hash verified.
- V3 artifacts: `artifacts/logml/early-warning/{manifest.json,results.json,warnings.test.jsonl}`. Results and application readiness: `docs/bgl-early-warning-results.md`. Commands: `python -m logml.early_warning train`, `python -m logml.early_warning evaluate`, and `python -m logml.early_warning replay` (default paths are the local artifact and demo scenario directories).
