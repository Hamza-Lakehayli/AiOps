# V8.1 — Scoped knowledge retrieval and incident memory

Baseline `01d374b`. The V7 shop and all detection, receipt and action paths stay
independent. This is a read-only investigation extension, not an intervention.

1. Use NVIDIA Nemotron 3 Ultra by default for the assisted CLI. Keep `local`
   (Ollama), `off` (no inference) and the explicit V8.0 `auto` mode. No provider
   is allowed to receive incident IDs, raw measurements, free text, or credentials
   in prompts. On failure keep deterministic evidence and retrieval available.
2. Maintain a profile-local versioned library outside the platform database.
   Load French lab runbooks with a content digest, capture observed recoveries
   from resolved incidents only, review explicitly, and retain withdrawal times.
   Reject self-matches, future approvals, unapproved revisions, stale releases,
   incompatible services, versions, scopes and journeys before ranking.
3. Reconstruct the monitored service version from timely deployment events.
   Default to knowledge available at initial confirmation. Offer a separately
   labeled retrospective view for reviewing old cases using today's library.
   Rank approved diagnostic checks and prior outcomes locally, using weighted
   token similarity or optional pinned MiniLM with automatic CUDA/CPU selection.
4. Ground a diagnostic check in a supported observation and compatible approved
   runbook. Return local citations, review/version information and precedents;
   reject forged pairings and abstain on insufficient or contradictory evidence.
5. Measure retrieval separately from diagnosis. Use deterministic relevance
   fixtures, negative controls for isolation/time/withdrawal, and archived lab
   incidents to check the memory lifecycle. Require zero forbidden retrievals
   and valid citations for every accepted answer. Report failures, latency and
   sample limits. Test offline without credentials. Publish French CMD usage,
   aggregate checks and roadmap on `main`; preserve the academic `PFA` branch.
