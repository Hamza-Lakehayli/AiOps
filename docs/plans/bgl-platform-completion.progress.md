# Progress — BGL platform completion

Non-Git workspace. The final hash check matches the baseline for the V1 manifest, V3 manifest, V1 report and default scenario (`9b1947ba`, `389d6a29`, `956ae7c6`, `a18c283b`). The frozen Qwen comparison hashes to `14adb78f`.

| Task | Status | Attempts | Evidence |
|---|---|---:|---|
| T0 | DONE | 1 | 73 passed, 2 opt-in skips; JS syntax passed. Dedicated Kafka started. |
| T1 | DONE | 2 | MinIO image registries unavailable; build uses checksum-pinned upstream Linux binary. Layered Spark image with Python 3.11; Spark 3.5.6/Hadoop 3.3.4 wrote and read one Delta row on MinIO. |
| T2 | DONE | 1 | Opt-in Bronze suite: 2 passed. A second Spark driver resumed the same checkpoint after a verified commit; the two Kafka keys and binary payloads matched exactly, with no duplicates. This was a restart between commits. |
| T3 | DONE | 2 | Live MinIO Silver accepted 10,396 envelopes (35 logs), zero quarantined for clean BGL. Opt-in Silver suite: 6 passed, including deduplication, quarantine and unpublished invalid replay. |
| T4 | DONE | 2 | Zero feature/score differences; 773 scores stored and read back on MinIO. Spark cutoff and empty-message fixture passed. Rebuilt Gold with the run manifest and repeated parity/readback: `artifacts/logml/lakehouse/bgl-gold-reverified/parity.json`. |
| T5 | DONE | 2 | After fixing decimal percentile serialization, a fresh load run reconciled 100,000 logs and 100,034 envelopes with zero lag or quarantined rows. Bronze 157.31 s (635.68 logs/s), Silver 34.76 s; ingestion p50/p95 174.84/189.94 s including wait before consumption. Peak Spark container 2.34 GiB; MinIO objects 6.13 MiB. Delta replay passed with SQLite event access denied (35 logs, 773 scores). |
| T6 | DONE | 1 | Deterministic emitter fixtures pass. Event IDs contain no scenario name or incident label. |
| T7 | DONE | 1 | Both synthetic modes delivered the emitter's exact 30 logs through Kafka and the API. Full mode used controlled inference; a separate Chromium quick run verified the synthetic source labeling. |
| T8 | DONE | 2 | Timing and API fixtures pass. Chromium verified BGL/synthetic source restoration at 360 px, per-model timing, and starting, refreshing and stopping full-mode Delta at 1440 px. Reproduced and fixed a boot race between source selection and snapshot restoration. The full BGL queue also passed against real Kafka with controlled inference: 35 logs in 33 windows, all responses retained after Kafka ended. |
| T9 | DONE | 1 | Local Ollama 0.40.3, CPU (verified by `ollama ps`), 4/4 attempts per variant. Baseline 1/4 valid, three `decision:unknown_id`, p50/p95 94.85/130.03 s; candidate 4/4 valid, p50/p95 71.81/89.30 s. Original load was over at comparison start; its retry shared CPU resources, so timings do not establish a speedup. No promotion or GPU claim. |
| T10 | DONE | 3 | Ten runs retained IDs across repeat imports and restart; each has one aggregate JSON artifact. A changed report copy imported separately. With MLflow stopped, the exporter failed independently and browser run `fa5fa71d62e84751bd7ac88ab4844318` completed from SQLite through Kafka (35 logs, 773 scores, Qwen disabled). |
| T11 | DONE | 2 | French guide, diagrams, desktop capture and Word report updated; Word reopened with 7 tables and 5 images. Fresh scenario generated 35 logs; nonce round-trip passed. Fixed transient broker metadata races and per-tick forest worker overhead under concurrent load. Final opt-in Kafka suite: 97 passed, 3 lakehouse skips, with MLflow stopped. Lakehouse opt-ins passed separately (Bronze 2, Silver 6, Gold 1). Latest broker regression run: 10 passed; default suite: 92 passed, 8 opt-in skips. JavaScript syntax passed. |

## Requirement coverage

| Requirement | State | Evidence |
|---|---|---|
| R1 · Kafka → Delta on MinIO | MET | Clean 10,396-envelope Bronze/Silver run, 35 logs, no quarantine; 773 Gold decisions read back. |
| R2 · Parity, recovery, scale | MET | [Score and feature parity](../../artifacts/logml/lakehouse/bgl-verification/parity.json), [Delta-derived Kafka replay](../../artifacts/logml/lakehouse/delta-replay.json), same-checkpoint recovery and [100,000-log load test](../../artifacts/logml/lakehouse/load.json) passed. |
| R3 · Synthetic source | MET | Deterministic emitter fixtures, both-mode Kafka/API checks, and desktop/mobile runs passed. |
| R4 · Timing | MET | Boundary, overlap, incomplete horizon and Qwen publication-time fixtures; browser per-model display verified. |
| R5 · Qwen diagnosis | MET | Stage/reason fixtures and [paired CPU validation](../../artifacts/logml/v4-warning-quality/citation-validation/citation-comparison.json) passed. |
| R6 · MLflow | MET | Local persistence, idempotency and artifact checks passed. Working 35-log quick replay during tracker outage. |
| R7 · Documentation and report | MET | [Demo guide](../demo-kafka.md), [tracking guide](../mlflow-tracking.md), [French report](../rapport-pfa.md), and reopened Word report. |

## Closeout

12 tasks complete; all seven requirements met. See the [demo guide](../demo-kafka.md) for the verified startup and test commands. The dedicated broker retained its cluster identity and data volume. SQLite remains the default source and the Silver export is opt-in.

The full BGL queue was verified with real Kafka and controlled inference. Real Ollama inference was measured on the four paired validation windows, not through a complete 33-window live pass. Gold parity covers the 35-log clip; the 100,000-log workload measured Bronze and Silver only. No RTX 4060 result, production throughput, or arrival-to-Delta-commit latency was measured.
