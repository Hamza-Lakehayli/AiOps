# Phase 2 — Nemotron and a single incident workspace

Type: FEATURE · [Parent and requirements](operator-readiness.md) · Executor: `run-plan` · Progress: `docs/plans/operator-readiness.progress.md` (untracked)

## Intended interaction

```text
Vue d’ensemble   Incidents                       Agent · 2 incidents
Applications     [Toutes les applications ▾]     [A storefront ×] [B catalog ×]
Incidents  4     [Tous les états ▾]              Ces incidents sont-ils liés ?
Prévention 3     ☑ A  Délai dépassé   storefront   Un appel vérifié relie A et B.
                 ☑ B  Délai dépassé   catalog     [A · E…] [B · E…]
Plus ▸              455 ms / limite 300 ms       [Comparer les causes]
                    ▸ Preuves et chronologie     [Votre question…] [Envoyer]
Réduire          ☐    Pression…       facturation
```

The left column is navigation. The queue and agent share the remaining width. Expanding a row reads evidence. Checking it changes the next question's scope. Neither action navigates. The agent labels its sources; evidence numbers are never global. Preserve the existing visual language, themes and French copy.

### T9: Make Nemotron background selection predictable
- Implements: R6, R12. Depends on: T0. Risk: high.
- Files: `ops86/operations.py` (`prioritize`), `tests/v87/test_operations.py`, `tests/v91/test_guidance.py`.
- Do: use `recommend` once to select among admissible diagnostic checks; skip a second prose call for NVIDIA. Render the selected check via `recommend_local` or `CHECKS`; attribute ranking to the model, wording to rules/catalogue. For one possible check use local wording without claiming a model decision. Record separate `ranking_status`, `wording_status`, elapsed time, `model_selected` and backwards-compatible overall `status`. Preserve explicit local provider behavior and `authority=False`. Keep two-stage legacy reports readable. Update `test_automatic_advisor_runs_without_browser_or_collection_lock` to assert one call and local wording while retaining lock, persistence and no-leak checks. In `test_guidance.py` keep mixed-authorship and rejection coverage via explicit historical report fixtures and add new ranking-only and invalid-choice assertions.
- Check: `python -m pytest -q tests/v87/test_operations.py tests/v91/test_guidance.py tests/v88` → one call maximum per NVIDIA background case, rejected checks use local evidence, no claims of generated wording.
- Fallback: derive a local choice-to-reference map from the supported hypotheses if some selected categories lack a specific `recommend_local` sentence; use the catalogue for missing evidence, labelled as such.
- Commit: `Ground NVIDIA check selection and separate advisor outcomes`.

### T9a: Ground interactive checks and measure rejection causes
- Implements: R6, R12. Depends on: T9. Risk: high.
- Files: `ops86/investigate.py` (`proposed_steps`, `_answer`), `tests/v87/test_conversation.py`, `tests/readiness/test_advisor.py`.
- Do: for interactive NVIDIA advice request one choice from fixed check IDs with eligible evidence aliases. Render the mapped French text locally. Accept legacy short prose only through the current vocabulary and shape validator with an eligible `ref` when one exists. Never claim authorship for locally mapped text. Leave explicit Ollama and `answer_impact` paths intact. Record timing and bounded rejection categories (invalid shape, count, vocabulary, reference, timeout, missing key), never raw questions or outputs. Adjust the accepted NVIDIA fixture in `test_conversation.py` to include a real eligible reference from the case; test the missing reference separately. Keep refusal, privacy and invalid-step fixtures.
- Check: `python -m pytest -q tests/readiness/test_advisor.py tests/v87/test_operations.py tests/v87/test_conversation.py tests/v88 tests/v91` → rejected three-step and wrong-ref examples return facts, valid selections have correct attribution, `off` makes zero calls. Test impact rejection separately from ranking.
- Fallback: transmit only eligible evidence aliases with a fixed check category and let Nemotron select one alias, then map it to a local check. Retain the validated legacy path and never relax rejection of unsupported text.
- Commit: `Bind interactive suggestions to eligible incident evidence`.

### T10: Build a case-scoped local comparison
- Implements: R7, R12. Depends on: T0. Risk: high.
- Files: `ops86/compare.py` (new `compare`), `tests/readiness/test_compare.py`.
- Do: take 2–5 `cited_case` snapshots in user selection order. Strip conversation and previous focus. Use `investigate.intent` plus comparison phrases (« liés », « en commun », « lequel en premier », « comparer »). Return `topic`, `cases`, `links`, `differences`, `unknowns`, `priority`, `authority:false`. Each case includes ID, temporary alias A–E, time, service, measured facts, verdict and case-local references. Reuse `answer(...,provider="off")` for per-case why, impact, next checks and contradictions. Respond explicitly to the question with a short synthesis; for priority prefer active over closed, supported mechanism over symptom, then earliest onset. Make this a triage heuristic, never an impact estimate. Reject action requests and clarify unknown intent. Resolve `A:E2` only inside A; ask for the alias for bare `E2`. No bulk action.
- Do: require same app/namespace, matching nonempty trace and the verified `ops88.agents.dependencies` span source event pair matching both confirmation triggers before claiming a direct link. Equal times, similar names, matching symptoms or a shortened trace alone are insufficient. Compare across distinct local apps without asserting a causal connection. Use `guidance.cited_case`, not raw document blobs. Carry references as `{id,ref}`; return only entries needed to display the answer.
- Check: `python -m pytest -q tests/readiness/test_compare.py` → `lab88.demo.workspace` links storefront and catalog, attributes 520/455/245 ms correctly, cannot name the blocking transaction, treats facturation separately, keeps livraison ambiguous, scopes two E1s, and makes no writes.
- Fallback: if older evidence lacks event pairs, report « Lien non établi » for those cases; never infer a join from service names. Use the explicit event pair for current demo cases.
- Commit: `Compare selected incidents using case-qualified evidence`.

### T11: Expose one bounded group question
- Implements: R6, R7, R12. Depends on: T9a, T10. Risk: high.
- Files: `ops86/server.py` (`Query`, `create_app`, `incident`, `ask`), `ops86/compare.py`, `tests/readiness/test_compare.py`.
- Do: add `POST /api/incidents/compare/ask` with strict `{ids,question,provider}`. Validate 2–5 unique local 32-hex IDs, trimmed nonempty question ≤400, existing provider enum. Resolve every ID under the monitor lock; fail the entire request if missing/inaccessible, never include Shop records. Copy snapshots and revisions, release lock before model work, recheck existence/revision/resolution before returning; 409 if changed. Keep existing single `/api/incidents/{uid}/ask` and delete/history behavior. Never call `remember` for groups. Return aliases bound to IDs, not database order.
- Do: for a group priority/next-step question only, permit one optional `nvidia` or explicit `local` ranking call using the existing capacity gate, fixed categories and temporary aliases only. Validate returned option membership; single-call timeout, saturation or bad output yields the local comparison with a clear status. No raw text, logs, measurements, IDs or names leave the host. Other comparison questions need no inference. Keep `--advisor nvidia` as the documented assisted launch and never silently retry via Ollama. Expose only provider readiness/default for the workspace, consistent with `incident`.
- Check: `python -m pytest -q tests/readiness/test_compare.py tests/v87/test_conversation.py tests/v88 tests/v91/test_impact.py` → duplicate, foreign, erased, oversized and stale selections fail atomically, no network for local rules, one anonymized call for assisted ranking, no individual histories written. `python -m ops8.nvidia probe` → connected when provisioned; record unverified if unavailable.
- Fallback: issue one `recommend` request over deduplicated allowed check categories, map it locally to matching cases without sending case aliases. Retain local ties and explicit abstention.
- Commit: `Add a bounded read-only multi-incident question endpoint`.

### T12: Lead with what happened on the overview
- Implements: R8, R6. Depends on: T0. Risk: low.
- Files: `ops86/static/operator.js` (`activity`, `activityList`, `overview`), `ops86/static/live.css` (`.activityFeed`), `ops86/static/signals.js` (`adviceView`).
- Do: render a short French action/result as the link, app · service and time as metadata. Derive from actual reason, counts, verdict, provider stage and plan state. Examples: « Délai HTTP dépassé », « 3 mesures analysées », « Contrôle priorisé par Nemotron », « Analyse locale utilisée », « Plan proposé », « Plan approuvé · non exécuté », « Plan expiré sans décision », « Retour à la normale confirmé ». Use « Dossier clôturé » without recovery evidence. Never infer execution. Translate `ACQUISITION_TIMEOUT` as an acquisition timeout, keeping the code in details. Preserve filters, targets and timestamps across overview, full timeline and inline case. Give links distinct accessible names including service. Keep all overview sections. Reserve one attention slot for an imminent forecast even during another open incident; prefer smallest ETA, link remaining risks. Avoid duplicating its pending plan.
- Check: `node --check ops86/static/operator.js` and `node --check ops86/static/signals.js` → exit 0. `python -m lab88.demo --port 18791 --advisor off` → at `http://127.0.0.1:18791/#home` and `#activity` events for one app have distinct titles and correct links. Use T17 fixtures to verify simultaneous risks and legacy statuses.
- Commit: `Name activity by outcome and keep imminent risks visible`.

### T13: Reduce the navigation to four destinations
- Implements: R9. Depends on: T0. Risk: low.
- Files: `ops86/static/index.html` (`#rail`, header), `ops86/static/live.js` (`pages`, `navigation`, `render`, `menu`, `route`), `ops86/static/live.css`.
- Do: show home, apps, incidents and prevention, plus a **Plus** disclosure for secondary destinations. Group live, logs, map, knowledge and learning under Applications; activity under Incidents; predictions under Prévention; shop and lab under Outils. Provide contextual links on those parent screens. Keep every `nav-<key>` ID or update `render` lookup, preserve `#ai`, `#predictions//models`, `#predictions//shop`, `#main`, per-app hashes, counts and `aria-current`. Auto-reveal the current secondary route. Add desktop « Réduire la navigation » / « Développer la navigation » with `aria-controls`, `aria-expanded`, label on every icon and keyboard-visible tooltip. Toggle `--rail` from 226 to 64 px. Store only preference `aiops-rail` with the theme's storage error handling. Default compact between 861 and 1199 px. Below 861 keep existing mobile focus, Escape and inert behavior.
- Check: `node --check ops86/static/live.js` → exit 0. `python -m lab88.demo --port 18791 --advisor off` → four visible destinations plus Plus, 13 reachable hashes, collapse increases content width by 162 px at 1440, persists through reload, mobile Escape restores trigger focus. Reuse a running review fixture instead of starting a duplicate.
- Commit: `Group secondary routes and add a collapsible desktop rail`.

### T14: Mount a stable incident workspace and inline evidence
- Implements: R10. Depends on: T0. Risk: high.
- Files: `ops86/static/live.js` (`route`, `drawView`, `workspace`, `openCase`, `render`), `ops86/static/signals.js` (`incidentDetails`, `procedureView`), `ops86/static/live.css`.
- Do: replace the `state.target` early return with one stable queue root and sibling `aside` labelled « Agent ». Keep filters visible. Replace only queue content on polling; keep chat mounted. Move the diagnostic, sources, objections, verified procedures, observed values, timeline, same-trace shortcuts, forecast and recovery into nonduplicated in-row disclosures. Reuse `caseFindings`, `planView`, `recoveryView`, `activityList`, and `preventionList` controls for a single applicable plan. Show relevant recent masked logs inline with a link to full logs. Retire the extra « Preuves et questions » route transition. Load detail on expansion, reconcile by ID and version, show retry only in the failed row. Cache open rows only. Restore focus, details and scroll by case ID, not index. Never request all case details every tick.
- Do: `#incidents/<app>/<uid>` opens the correct page of ten, expands and focuses that row in the same queue; invalid targets show a dismissible message. Preserve links from `operator.js`, `openLog`, `liveCharts`, `preventionList` and same-trace navigation. For this commit embed the existing single-case chat for an explicitly focused case. T15 replaces focus-based scope with checkboxes. Use two columns when content fits at least 580 + 340 + 16 px, otherwise stack with a jump link pending T16.
- Check: `node --check ops86/static/live.js` and `node --check ops86/static/signals.js` → exit 0. `python -m lab88.demo --port 18791 --advisor off` → follow an activity link; list, filters, cited passage and single-case chat remain available together through two refreshes and browser Back.
- Fallback: use one stable inline evidence region immediately below each expanded summary row and patch just the details within it; never reparent the active form on a timer.
- Commit: `Keep incident evidence and investigation in the queue`.

### T15: Make checked IDs the only conversation scope
- Implements: R7, R10. Depends on: T14. Risk: high.
- Files: `ops86/static/signals.js` (`incidentTable`), `ops86/static/live.js` (`state`, `route`, `drawView`, `evidenceChat`), `ops86/static/live.css`.
- Do: add a native labelled checkbox per local row only, inside the first cell outside the disclosure button. Remove the live full-row `.incidentTrigger::after` overlay; keep Shop behavior. Maintain an ordered set separate from `state.expanded`, app filter, target and page index. No checks → visible helper « Cochez un incident pour poser une question » and disabled send. One → current chat and history. Two to five → group UI in T16; until then show selection count with send disabled. At five, allow unchecking, explain the limit. Show removable chips with service, timestamp, aliases and « Tout désélectionner ». Keep hidden selections visible in chips with count outside filters. Resolved stays checked; deletion removes it with a live notice and invalidates the pending request. Never silently include the first row, a hidden unchecked case or a deep-link target. Keep selection only in memory. Reset on leaving Incidents; changing filters within Incidents preserves selection.
- Check: `node --check ops86/static/live.js` and `node --check ops86/static/signals.js` → exit 0. `python -m lab88.demo --port 18791 --advisor off` → Space toggles only the checkbox; Enter expands independently; selecting, filtering, unchecking and clearing update chips and send state consistently.
- Fallback: put the checkbox in a separate leading cell with a real header, adjust `colSpan` and responsive cell selectors only for `.incidentTable.liveCases`.
- Commit: `Scope incident questions to explicit checkbox selections`.

### T16: Connect the comparison and keep the agent within reach
- Implements: R6, R7, R10. Depends on: T11, T15. Risk: high.
- Files: `ops86/static/live.js` (`evidenceChat`, `api`, `drawView`), `ops86/static/signals.js` (group reply renderer), `ops86/static/live.css`.
- Do: send one `incidents/compare/ask` request for 2–5 IDs. Show « Ces incidents sont-ils liés ? », « Lequel vérifier en premier ? » and « Comparer les impacts ». Display synthesis first, then per-case facts, differences, unknowns and labelled citations opening the right evidence inline. Render untrusted text through `el`/`textContent`. Show provider, ranking vs local wording, failure and latency only where used. Keep explicit model choice while in the workspace. Group clear removes only in-memory turns. Preserve single-case deletion and eight-turn history.
- Do: snapshot ordered IDs and increment request generation on selection changes, clear, navigation and deletion. Ignore stale replies even after A→B→A. Keep draft and replies across refresh/filter changes for unchanged selection. Start a clearly empty group conversation when scope changes. Keep errors and retry in the pane rather than hidden `dialogError`. At wide widths use a sticky agent with scrollable replies and visible composer. On narrow widths use a same-page « Agent (n) » button opening a bottom sheet with the same form, focus containment, Escape, close, focus return and no covered list controls. No URL change on ask.
- Check: `node --check ops86/static/live.js` → exit 0. `python -m lab88.demo --port 18791 --advisor nvidia` → check storefront and catalog, ask the first prompt, see a cited comparison; replace one with facturation and see no asserted link. Inspect requests for exact checked IDs and no per-case fan-out. No stale response or keyboard trap.
- Fallback: use a native dialog for the mobile sheet and move the existing pane only on breakpoint changes; never duplicate forms or histories.
- Commit: `Ask one grounded question across checked incidents on desktop and mobile`.

### T17: Verify the complete operator journey
- Implements: R7–R10, R12. Depends on: T12, T13, T16. Risk: high.
- Files: `lab_readiness/console.py`, `docs/operator-journey-checks.md`, `docs/v91-operator.md`.
- Do: create a temporary fixture based on `lab88.demo.workspace`, `collect=False`, rules only. Add 12 uniquely timed resolved host cases, one active imminent forecast, a source with multiple activity stages, an obsolete deep link test value and one changing case. Drive refresh from the local fixture clock, never operational data. Document steps and results for 320, 390, 768, 1440 and 1920 px, light/dark, keyboard, zoom and reduced motion. Test page 2 selection, app/status filters, hidden chips, open/reorder, draft retention for three polls, deleted IDs, stale replies, group clear, single history, missing key, model rejection, offline retry, focus return, deep links, consent dialog expiry, all 13 routes and Shop isolation. Record actual input position and console errors. Update French operator instructions and include a two-case example.
- Check: `python -m lab_readiness.console --port 18792` → browser at `http://127.0.0.1:18792/#incidents` passes the matrix with no page overflow, no wrong-case citation, no navigation to ask, no lost focus or draft and no console errors. `python -m pytest -q tests/readiness tests/v91 tests/v88` → green.
- Fallback: serve the fixture on another free loopback port; if DevTools is unavailable use Playwright MCP with the same recorded assertions and widths. Never claim browser success from syntax checks.
- Commit: `Document and reproduce the single-screen incident journey`.

## Phase exit

Pass T17 and the T11 privacy tests. Close only fixture servers launched for testing. Continue with [phase 3](operator-readiness-3.md).
