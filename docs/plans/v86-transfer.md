# V8.6 — Infrastructure and independent transfer

Feature · reference `52fa92c` · study `transfer01`. No changes to the V8.4
monitor, V8.5 learning policy, V8.2 investigator, shop or previous evidence.

1. Use Docker's [Example Voting App](https://github.com/dockersamples/example-voting-app/tree/1df1971b6b289f9686d14df900d28b141b495ba6)
   unmodified (Python vote, .NET worker, Node result), PostgreSQL 17 and Redis
   7.4, with digest-pinned Linux containers. Its Redis is a **queue**. Add an
   explicitly separate Redis read-through cache experiment for result counts;
   report that probe separately. Internal network, no host ports, no host
   credentials or Docker socket inside the lab. Only tear down the new unique
   Compose project. Record preflight and refuse nonempty data or broken receipts.
2. Translate upstream architecture and deployment settings into English V8.4
   statements. Declare experimental thresholds as lab objectives, not extracted
   vendor SLOs. No past logs, trained model, provider calls or pre-populated
   state. Record the need for application-specific measurement mapping and
   missing causal instrumentation. Freeze contract, image references, evaluator
   and controller hashes before collecting outcomes.
3. Use real wall-clock requests in 60 s UTC windows, 24 observations per service
   per minute. First cold PostgreSQL contention before learning. Nine minutes
   clean training; allow only complete, reconciled healthy windows into a
   temporary journal, require ≥8 per service and freeze before testing. Use
   8 fresh test windows: long and short SQL locks, long and short Redis queue
   pauses, sustained and small vote bursts, long and short cache pauses. Keep
   customer IDs synthetic. Reconcile every accepted vote with DB ID and choice
   after drainage; check worker progress, cache hit and result HTTP readiness.
4. The test controller owns treatments, never pass schedules, labels, SQL text,
   container names or receipt identities as features. Normalize measured round-trip
   times, status and observed queue depth/head age only. Compare frozen V8.4 to
   V8.5 on identical timestamps (fresh event buffers per episode, retained reviewed
   state). Require exact cold-output parity. Report ranking as first unique
   flagged **service** in observation time followed by up to two others. V8.5
   per-minute advisories append at minute close, ties by service ID. Count
   generic symptoms separately from specific mechanisms. No claim of LLM RCA.
5. Score all long treatments vs controller target, all short controls for false
   alerts, delay, abstentions, matched references, baseline support, changed
   state, exposure, collection time and egress configuration. Report both
   application-only and cache-inclusive totals. Require zero lost or duplicate
   writes, unauthorized actions, cross-scope signals, unverified labels or
   learning on test data. Require better held-out outcomes without higher false
   alarm cost for promotion. A single small study cannot qualify field accuracy,
   distributed trace transfer, or automatic remediation.
6. Verify receipts and replay, publish redacted results and French CMD instructions,
   update roadmap and run regression tests. Runtime or coverage failures result
   in a recorded hold, not tuning the thresholds or replacing failed test cases.
