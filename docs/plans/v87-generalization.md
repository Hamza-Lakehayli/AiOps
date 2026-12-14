# V8.7 — Autonomous onboarding and diagnostic generalization

Feature · baseline `0417067`. Integrate in the live console, not another dashboard.
No new monitoring agent per workload, inference during import, network discovery by
scanning, prior customer history, deployment permissions or automatic actions.

1. **Onboarding.** Add local discovery from ordinary English/French Markdown and
   text, release headings, prose, Compose dependencies and OpenAPI operations.
   Keep the original V8.4 parser available. Show source and transformation,
   unparsed facts, uncertainty and connection instructions before registration.
   No inferred numeric SLO, silent version change or arbitrary command execution.
2. **Reusable collection.** Accept a bounded subset of OTLP/HTTP JSON logs,
   spans and gauges with required service.name/service.version and the application
   namespace. Scope all data to the selected app. Normalize through V8.4/5,
   reject stale/duplicate/unknown or conflicting records and avoid raw payloads.
   Document supported metrics and limits. Keep existing HTTP, text and JSON modes.
3. **Discovery and investigation.** Join parent/child span IDs within one
   trace, application and time window. Show confirmed, declared-only and
   observed-only edges in the map and attach related evidence to investigations.
   Distinguish measured SQL lock waits from slow requests and HTTP concurrency.
   Unknown wait evidence never proves contention. Keep AI output constrained.
4. **Persistence in shadow.** Evaluate repeated numeric deviations on two
   consecutive complete minutes in the same service/regime. Exclude gaps,
   missing data, maintenance, synthetic, deployment and unready windows. Keep
   novelty visible without treating it as an incident. Never suppress documented
   breaches. Report recall and time penalty alongside false signals.
5. **Fresh transfer `generalize01`.** Use a separate internal, disposable
   Compose network, pinned stock PostgREST v14.1 and PostgreSQL 17, no host
   ports. Use a read-only anonymous test resource, a separate controller and
   observer, no customer identifiers. Freeze code, documentation, schedule,
   image references and measurements before analysis. Six repetitions in seeded
   order (8,700,000) each of sustained table lock, sustained query delay without
   table contention, short lock and normal reads. Five requests per episode;
   first three affected in long cases, only the first in brief controls. Long
   delay 450 ms, brief lock 100 ms. Measure actual HTTP round trips and
   PostgreSQL ungranted relation lock age from a separate session. Use a
   documented 300 ms request threshold and 150 ms direct lock threshold.
   Compare latency alone with additional measured evidence on the same requests.
   Score detection after two independent consecutive breaches, correct lock
   identification, abstention on lookalikes, false incidents, clock integrity
   and receipts. Do not infer trace spans inside uninstrumented software.
6. **Paired learning test.** On both V8.5 contracts run 20 fresh sequences
   each from seed 8,710,000, empty local journals and eight verified training
   minutes. Compare raw and persistent shadow advice on three-minute slowdowns,
   isolated spikes, persistent benign drift, novel log templates, broken
   coverage and documented breaches. Report eligible minutes and delays. No
   tuning on held-out outcomes. Synthetic summaries never warm operator profiles.
7. **Release.** Tests for scope, temporal validity, evidence pairing, controls,
   browser operation and preserved registrations. Publish aggregate results,
   French CMD instructions, limitations and decision. These samples cannot
   qualify deployment, general field accuracy or corrective actions.
