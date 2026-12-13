# V8.0 — Read-only investigation foundation

Start from `f1e494b` on `main`. Keep V7 detection, evidence and the `PFA` snapshot
intact. This iteration collects and correlates evidence; no response permissions.

1. Build an offline-first CLI that reads the initial incident revision from the
   active V7 lab profile. Fix the scope to `pilot/lab`, journey to `checkout` and
   the cutoff to the original decision tick. Exclude late projections, other
   clients, future changes and recovery information.
2. Produce a bounded case record with measured symptoms, delivery gaps, logs,
   queue and dependency metrics, trace correlation and recent changes. Reference
   stable evidence IDs, distinguish contrary signals and abstain when evidence
   is insufficient. A nearby deployment is context, not proof of fault.
3. Add an optional NVIDIA Nemotron 3 Ultra configuration check using `NVIDIA_API_KEY`.
   Per operator instruction, `--advisor auto` tries local Qwen for eight seconds,
   then Nemotron only on timeout. Only send allowlisted categories and ephemeral
   citation aliases. Validate the chosen diagnostic check and citations locally;
   preserve the local report if inference fails. No raw events or credentials in reports.
4. Test isolation, chronology, citation integrity, benign lookalikes, gaps and
   provider errors. Replay the local `stable01` incident archive read-only.
   Document Windows CMD usage and observed limitations in French.

Subsequent phases: V8.1 scoped knowledge and retrieval; V8.2 independently labeled
cause ranking and grounded model comparisons; V8.3 operator interaction. A small
historical replay is not an independent measurement of diagnosis accuracy.
