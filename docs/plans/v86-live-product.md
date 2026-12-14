# V8.6.1–V8.6.6 — Unified live product before V8.7

Baseline `760048f`. A French, loopback-only desktop workspace on port 8790.
Use existing Python, FastAPI, browser JS and psutil. V7 operational control,
archived studies, V8.3 demo and the V8.4/5 decision engines remain separate.
Never present a fixture, old incident or missing sample as a healthy live server.

1. **V8.6.1 navigation** — one application shell with overview, live activity,
   infrastructure, application registration, searchable logs, incidents,
   predictions, investigation, service map, knowledge and learning views.
   Test phone/desktop layouts, keyboard access, disconnect and empty states.
2. **V8.6.2 local agent** — sample real CPU, memory, filesystem occupancy,
   network counters, process resource consumption and configured local HTTP
   health endpoints. Never scan a network or follow redirects. Keep history
   bounded and collect without a browser open.
3. **V8.6.3 ingestion** — accept scoped V8.4 JSON events and follow append-only
   JSONL inboxes from their current end. Display only masked messages, measured
   fields and scoped trace aliases. Support filtering, pause and linked detail.
4. **V8.6.4 onboarding** — register a loopback health endpoint or upload a
   document set, inspect generated checks, save per-app contracts and reveal
   connection instructions. Support persisted configuration and removal.
5. **V8.6.5 investigation** — deduplicate active detections, retain their
   evidence and resolution, inspect causal limits, ask questions and optionally
   request a constrained NVIDIA or Ollama check. Distinguish experimental
   projections from confirmed incidents. Provide an authenticated bridge for
   V7 shop data and V8.2/3 investigations. No remediation authority.
6. **V8.6.6 learning** — show V8.5 window support, learned bands, novelty,
   exclusions and model revisions with explicit human review. A learned
   advisory must not create a confirmed incident. Keep V8.4 available.

Verify with isolated API tests and an actual local HTTP service going down and
recovering, document import, log/trace correlation, end-of-minute learning and
Chrome interaction. Publish French CMD instructions and validation on `main`;
preserve `PFA`. Docker/Kubernetes discovery, arbitrary log parsing and OTLP
connectors belong to V8.7, not this integration.
