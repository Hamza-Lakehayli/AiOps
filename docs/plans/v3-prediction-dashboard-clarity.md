# V3 — Make the live prediction dashboard readable

Type: FEATURE · dashboard clarity and chart bug fix  
Executor: `run-plan`, after explicit execution request. Progress: `docs/plans/v3-prediction-dashboard-clarity.progress.md`.

## Goal

The **Prédiction en direct** card should answer three questions at a glance: what is the pipeline's current status, what has it counted, and what should the operator watch? Keep the log feed as it is. The score chart is an optional technical view that must display real data after scoring begins.

| ID | Requirement | Acceptance check | Source |
| --- | --- | --- | --- |
| R1 | Put operational KPIs in **Prédiction en direct**, with the live status next to its title and no raw scores in the card. | The card alone shows processed lines, log warnings, errors/critical lines, and observed BGL alarms. Badge shows **Normal**, **Alarmant**, **Critique**, or a neutral waiting/unavailable state. | User |
| R2 | Use readable explanations and keep observed problems, forecasts, and simulated follow-up distinct. | A rule-only trigger reads **« Des problèmes récents dans les logs justifient une vérification. »**; a forecast trigger explains that a BGL alert is expected within 10 replay minutes. No unexplained threshold announcement in the main view. | User |
| R3 | Make **Évolution des scores** render genuine data. | Opening it after a scored replay gives a visible SVG with actual score points and a readable time range; before scores exist, it explains what is missing. The chart also works on reload and at mobile width. | User |
| R4 | Preserve the log feed and replay behavior. | Feed contents, order, counters and scroll behavior are unchanged. Simulate, stop, refresh, and the existing benchmark still work. | User + derived regression guard |
| R5 | Replace the latest-decision view in **Résultats des modèles** with a per-log table. | Each retained log appears once, with separate **Score** and **Seuil** columns for each variant. Rows update after scoring and survive a browser refresh. | User |

## Starting point and diagnosis

- `logml_demo/static/index.html` currently puts two numeric score tiles in the prediction card and duplicates the most useful counters in a separate **Bilan du traitement**. `demo.js::renderPredictionBadge`, `renderPrediction`, `renderFindings`, `renderScores`, and `renderModelEvents` write these surfaces.
- **Chart defect reproduced in Chrome** on the completed `35 / 35 lignes` run. The API snapshot contained **150 retained scores**. Opening **Évolution des scores** created **450 SVG points**, but the SVG still had the HTML `hidden` attribute and computed `display: none` with a zero-sized rectangle. `renderChart` writes `svg.hidden`, which does not reflect the `hidden` attribute on an SVG element; `demo.css` explicitly hides `[hidden]`. Use `svg.toggleAttribute("hidden", !hasData)` instead. The old full-week X axis also put all 450 points in a narrow strip near the right edge because only the latest 150 ticks were retained.
- Existing API fields are enough for the card and chart: `logs_consumed`, `logs_total`, `severity_counts`, `references`, `prediction`, `simulated_reviews`, `last_simulated_review`, `episodes_after_early_review`, and `timeline`. Use snapshots for card totals and chart history, not the paginated, bounded browser event feed. The per-log table needs an additive field on the retained log rows: `RunRecord.logs` keeps 200 logs, but `RunRecord.timeline` keeps only 150 decisions, so a client-side timestamp join would lose earlier scores on long runs.

## Display decisions

- **Lignes traitées**: `logs_consumed` plus `/ logs_total` when a positive total is known. **Avertissements des logs**: `severity_counts.warning`. **Erreurs et lignes critiques**: `severity_counts.error + severity_counts.critical`. **Alarmes BGL observées**: `references.length`. The fourth KPI counts observed reference episodes; simulated review requests stay in a separate text row so they are not mistaken for observed alarms.
- Reuse the existing state rules: **Critique** when the current forecast reaches its threshold for an upcoming BGL alert; **Alarmant** when the severity rule sees a recent problem but the forecast has not reached its threshold; **Normal** when no problem is detected and the available model is below threshold. Use neutral labels when a forecast cannot be evaluated. A past `FATAL` line affects observed severity and does not itself make the forecast critical. BGL cannot establish imminent server failure.
- Put one visible explanation below the badge/KPIs. Keep **Gravité observée** for the worst level seen in the logs so far, without a duplicate prediction summary. Retain simulated follow-up with its explicit label. Keep raw scores only in the lower technical details and graph. The three plotted series are the existing V1 **rule**, **structured forest**, and **hybrid forest**; label them as such so the graph is not confused with the V3 forecast badge.
- Keep the chart section expandable. Plot the latest retained scores against their thresholds; explain that `1×` is the alert cutoff. Use a time axis bounded by the earliest and latest displayed score timestamps, padded by one minute for a single point. Keep gaps unconnected and show only reference/warning markers within the chart's time range. No fake values before scoring.
- In **Résultats des modèles**, use one row per consumed log (including duplicate timestamps and distinct events with identical text), in feed order. Identify each row with its UTC timestamp, severity level, and message. Group columns by variant: **Règle de sévérité**, **Forêt numérique**, **Forêt + embeddings**, and **Modèle expérimental V3** when present; each group has **Score** and **Seuil**. The same minute decision may appear in several rows. Add the explanation: « Chaque ligne affiche les scores de la première décision prise après sa réception. Les modèles évaluent une fenêtre de logs, pas chaque ligne séparément. »
- The first decision for a log at timestamp `s` is exactly `next_tick(s)` (`logml/windows.py`). A tick at timestamp `s` precedes the log and must not be assigned to it. Before that decision arrives show **En attente**; if it produces no score, show **Non scorée**. Mark pre-visible logs **Préchauffage**. If the run stops or fails before the tick, mark the row **Non scorée**. Never copy the last score into an unscored row. The table uses the same 200-log retention as the feed; say when older rows have been discarded.

## Tasks

### T0 — Record the baseline
- Implements: R3, R4 (enabler). Depends on: none. Risk: low.
- Files: `docs/plans/v3-prediction-dashboard-clarity.progress.md`.
- Do: record current Git status, the observed chart defect, and baseline test output. In the current no-Git workspace, do not initialize Git. If it has since become a repository, use `plan/v3-prediction-dashboard-clarity` and preserve existing work.
- Check: `node --check logml_demo/static/demo.js` and `python -m pytest tests/logml tests/logml_demo -q` pass; two Kafka skips are expected without opt-in.
- Commit: `chore: record prediction dashboard baseline`.

### T1 — Replace score tiles with a status summary and KPIs
- Implements: R1, R2, R4. Depends on: T0. Risk: low.
- Files: `logml_demo/static/index.html`, `logml_demo/static/demo.js`, `logml_demo/static/demo.css`.
- Do: move the existing KPI IDs (`logs-consumed`, `log-warnings`, `log-errors`) into the prediction card, add `observed-alarms`, and remove the duplicate **Bilan du traitement**. Use a four-column KPI grid on desktop and two columns on mobile. Keep the status beside the title and make its existing description visible. Remove JS writes and CSS for the removed model/rule score tiles. Make `renderPredictionBadge` explain the state in plain language rather than naming a threshold or a model. Remove `model-summary` and `model-events` from **Gravité observée** and their corresponding JS writes. Keep the explicit simulated-review row: use « Vérification conseillée : des problèmes récents ont été détectés. » when a review is issued and « Vérification déjà demandée récemment. » during its cooldown. Keep the observed severity counts and log feed code.
- Check: `node --check logml_demo/static/demo.js` passes. In Chrome at 1280×800 and 360×800, inspect the card on a completed default replay: 35 processed lines, 0 log warnings, 12 errors/critical lines, 9 observed alarms, and 5 simulated review requests. Confirm no raw model/rule score in the card, no duplicate counters or horizontal overflow, and original ordered logs still present.
- Commit: `feat: summarize live predictions with operator KPIs`.

### T2 — Restore meaningful score plots
- Implements: R3, R4. Depends on: T0. Risk: high.
- Files: `logml_demo/static/index.html`, `logml_demo/static/demo.js`, `logml_demo/static/demo.css`.
- Do: in `renderChart`, toggle the SVG's `hidden` attribute explicitly. Read scores and observed references from `view.run.timeline` and `view.run.references`; continue to use `view.warnings` for historical warning markers. Trigger drawing after `updateRunSnapshot`, on expansion, and on width change. Avoid rebuilding when the section is closed or its measured width is zero. If there are no scores, show the appropriate idle/running/completed message using the existing placeholder. Apply the retained time range and filter markers to it. Label the section as V1 technical history.
- Check: `node --check logml_demo/static/demo.js` passes. After at least one consumed score, expand the chart and inspect `#score-chart`: no `hidden` attribute, positive rendered width/height, and at least one real point per available series. On the completed 35-line run, verify the visible domain reflects the retained timestamps and the curves are not crushed against one edge. Reload and reopen; chart scores must render even when older events expired. Check the idle placeholder and mobile width.
- Fallback A: if SVG visibility still clashes with CSS or browser reflection, put the SVG inside an HTML wrapper and toggle the wrapper's `hidden` property instead. Keep the same plot and user-visible checks.
- Commit: `fix: render the live score history`.

### T3 — Retain the first scored decision for each log
- Implements: R5. Depends on: T0. Risk: high.
- Files: `logml_demo/service.py`, `tests/logml_demo/test_api.py`.
- Do: in `_on_consumed`, add the stable Kafka `event_id` and a per-log score state to the retained log row. Use `logml/windows.py::next_tick` to associate the result of the first strictly later tick with the pending rows. At that tick, save only its timestamp, the actual V1 scores and thresholds, and its optional `experimental_prediction`. If no result is returned, record `unscored`. Update only bounded `RunRecord.logs` under the existing lock, replacing records or returning immutable copies so an earlier API snapshot cannot be mutated. Keep the `/events` log payload and log feed behavior intact. Never load scores from artifacts or use `RunRecord.timeline` to recover old row scores. On terminal snapshots, present pending rows as unscored without altering the count or their original timestamps.
- Check: `python -m pytest tests/logml_demo/test_api.py -q` passes. Add regression assertions for two distinct logs in one minute, a log exactly on a minute boundary, pending/terminal behavior, warm-up, reset on a new run, and existing per-log scores after the corresponding score tick is evicted from the timeline.
- Fallback A: if adding fields to `recent_logs` complicates snapshot isolation, return a separate `log_results` mapping keyed by retained `event_id`; evict entries when their log row leaves the buffer and keep the same timing, persistence, and test checks.
- Commit: `feat: retain score snapshots per consumed log`.

### T4 — Replace the latest-decision view with the per-log table
- Implements: R5, R4. Depends on: T3. Risk: low.
- Files: `logml_demo/static/index.html`, `logml_demo/static/demo.js`, `logml_demo/static/demo.css`.
- Do: replace `#score-body`'s three latest-only rows inside **Résultats des modèles** with a semantic table using the column groups above. Have `updateRunSnapshot` render or update each row by stable event ID, including rows whose decision arrives after their insertion. Use `textContent` for original log messages, meaningful column headers, `—` for unavailable numeric values, and explicit **Désactivé** for a real disabled threshold. Hide the V3 group when no retained row has a V3 score; if some rows lack that variant, leave their cells empty with `—`. Keep **Avertissements simulés** and **Alertes BGL observées** underneath. Remove the old last-decision DOM writers and unused state while preserving chart and warning-event processing; the feed's rendering and scroll code stay intact. On narrow screens contain horizontal scrolling in the table region, not the whole page.
- Check: `node --check logml_demo/static/demo.js` passes; in Chrome, **Résultats des modèles** shows 35 distinct log rows after the default run, with actual Score/Seuil values for scored rows and a labelled state for unscored rows. An early row retains its values after refresh; at 360 px the table scrolls without widening the page.
- Commit: `feat: show model scores and thresholds for each log`.

### T5 — Verify the whole dashboard and align the demo guide
- Implements: R1–R5. Depends on: T1, T2, T4. Risk: high.
- Files: `docs/demo-kafka.md`, `docs/plans/v3-prediction-dashboard-clarity.progress.md`.
- Do: use the existing launch commands in `docs/demo-kafka.md`. In Chrome DevTools, run the default clip, verify KPI increases while logs arrive, refresh mid-run, open the graph before and after scoring, and check the completed per-log table at desktop and mobile widths. Verify stop with a separate run. If the default run does not exercise all three status badges, verify the missing states with locally intercepted browser snapshots, clearly labelled as fixtures. Update the guide to describe the card, its four counters, the readable review messages, the optional V1 graph, and how the per-log table associates a line with its next minute decision. Record checks in progress.
- Check: `python -m pytest tests/logml tests/logml_demo -q` and `node --check logml_demo/static/demo.js` pass; browser verification meets R1–R5 and has no unexpected console errors.
- Fallback A: if Chrome DevTools is unavailable, run the same browser checks with Playwright. If the broker is unreachable, verify rendering with intercepted snapshots, record the live replay check as blocked, and do not count fixtures as Kafka evidence.
- Commit: `docs: verify the clearer prediction dashboard`.

## Final traceability

| Req | Tasks | Verified by |
| --- | --- | --- |
| R1 | T1, T5 | Real totals and status visible in one card; responsive layout. |
| R2 | T1, T5 | Readable state and follow-up messages; observed alarms separated from predicted alerts. |
| R3 | T0, T2, T5 | Reproduced the hidden SVG; real points rendered and retained on refresh. |
| R4 | T0, T1, T2, T4, T5 | Existing test suite and real browser replay/stop/refresh. |
| R5 | T3, T4, T5 | Default run shows 35 log rows with per-variant scores and thresholds; exact tick association and retention verified. |

**Out of scope:** changing model thresholds, training or retraining, changing the replay dataset, altering the log feed, or treating BGL alert labels as confirmed server failures.
