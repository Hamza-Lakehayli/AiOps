# V8.1.1 — Application documentation ingestion

Baseline `b956f35`. Keep V7 and the V8.1 incident library intact. Local retrieval
must not send documents, paths, questions or raw telemetry to a provider.

1. Build a versioned application package: scope, journey, application, revision,
   service versions, topology and an explicit list of local sources. Supply actual
   shop architecture, service, resource, fault, recovery and OpenAPI examples.
2. Parse Markdown/text, text PDFs, Word DOCX and OpenAPI JSON/YAML. Bound input
   sizes and passage count. Reject external paths and empty extraction. Keep a
   source digest, locator (heading, page, block or endpoint) and passage digest.
3. Stage an immutable snapshot outside the operational store. Show its contents,
   explicitly approve and withdraw. Select as of the incident or label a current
   retrospective view. Enforce scope, journey, application and deployment versions.
4. Search passage text locally with lexical and hybrid MiniLM ranking. Return
   stable citations resolvable to the exact source revision. Demonstrate generic
   onboarding on a second fixture and preserve an inference-free mode.
5. Validate known passages, wrong versions, changed files, historical approval,
   withdrawal, tampering and format handling. Publish French usage and aggregate
   results. Passing document retrieval does not qualify root-cause diagnosis.
