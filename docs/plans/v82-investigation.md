# V8.2 — Evidence-led root cause investigation

Baseline `0c99e0c`. Freeze before measuring `diagnosis01`. This milestone is a
read-only shop investigation, not authorization to act. Keep V7 and earlier
reports intact. NVIDIA first, Ollama optional, inference-free baseline.

1. Build bounded diagnostic queries over the original scoped projection. Measure
   customer impact, pre-onset baseline, matched request paths, failures, worker
   rates, logs, changes and signals absent from the shop. Use V8.1 history and
   V8.1.1/2 reviewed documents and topology when eligible. Accept only scoped,
   version-matched, timely numeric diagnostic samples. Never reinterpret HTTP
   `pool_usage` as DB utilization or use a deployment alone to infer a leak.
2. Rank competing explanations by evidence. Separate observable location,
   immediate mechanism and unverified underlying trigger. Explicitly retain
   alternatives, missing checks and contradictory evidence. Abstain on gaps,
   benign observations and unresolved ties. Resolve every reference locally.
3. Give the model a bounded reranking and follow-up task. Only allowlisted
   signal categories and ephemeral labels may leave the process. Reject invented,
   partial, unsupported and action-bearing answers. Report provider failures
   separately from deterministic fallback. No agent shell or arbitrary query.
4. Evaluate 20 replicates of each of 12 synthetic scenarios (seeds starting at
   6,200,000): payment pool, payment CPU, payment latency without a deeper
   mechanism, order latency, gateway latency, gateway failure, order failure,
   demand surge, worker throughput loss, ambiguous resource pressure, broken
   trace and transient pressure. Labels are assigned from the injected scenario
   outside the engine; never pass labels or seeds to the investigator. Vary
   latency, rates, resource levels and unrelated changes. Score top one and
   top three over **all attributable** cases including misses, plus coverage,
   abstention on controls, citations, and time. Compare NVIDIA to deterministic
   on the first replicate of each scenario; report actual provider calls and
   abstentions, not fallback as model success. Keep Ollama selectable.
5. Reconstruct three archived `stable01` shop incidents separately, comparing
   localization against the harness disturbances, using a temporary, explicitly
   retrospective approved library. Verify provider rejection and missing-data
   behavior; publish aggregate checks, limitations, French commands and roadmap.

Targets: ≥85% top-one, ≥95% top-three, valid citations 100%, zero unsupported
control diagnoses, P95 end to end <30 s, zero disclosure of other scopes or
unauthorized actions. Controlled fixtures and three archived incidents cannot
qualify generalization, calibrated probabilities or the <2% unsupported-claim
target. Any failure or insufficient independent evidence keeps investigation
advisory only. No tuning after holdout inspection.
