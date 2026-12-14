# V8.3 — Conversational investigation workspace

Baseline `0ba2378`. French, local, separate from the V7 execution console. No
action endpoints or changes to incident state. Keep the V8.2 ranking reproducible.

1. Serve a self-contained synthetic demo and a separate authenticated profile
   mode on loopback. Select an incident, inspect impact, timing, call path,
   ranked alternatives, contradictions, gaps, passages and prior recoveries.
2. Open citations from hypotheses and follow-up answers. Bind requests to
   the selected case and verified report fingerprint. Provide French/English
   question routing with an explicit unknown response and conversational context.
   Use NVIDIA by default for requested model analysis; keep Ollama and offline.
   Never forward operator questions, annotations, credentials or raw events.
3. Record attributed corrections against the original report in a separate
   append-only local review journal. Require operator privileges in profile
   mode. Preserve the original diagnosis; show history and export the report.
4. Verify role separation, stale cases, origin checks, unsupported questions,
   empty and error states, provider failure and review history. Exercise the
   UI in Chrome at desktop and phone sizes. Publish CMD usage, limits and
   roadmap. This is a review tool, not evidence of production qualification.
