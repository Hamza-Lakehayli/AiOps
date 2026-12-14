# V9.1 — Operator experience

Baseline `4fc4b7f`. Keep the French console, its local stores and existing
read-only operational boundary. Use the V9 review as the acceptance checklist.

1. **Decisions.** Require fresh, relevant evidence for approval in both the
   UI and the server. Keep refusal available, show the last observation, and
   deep-link to a unique plan. Handle old API responses without claiming a
   network outage. Restore keyboard focus on drawer dismissal.
2. **Overview.** Prioritize application health, incidents, forecasts and
   decisions. Move machine readings below operator work. Restrict registration
   to overview and applications. Separate lab and study views from decisions.
3. **Activity.** Persist events for actual detection, specialist outputs,
   advisor status, proposal, decision and recovery. No invented step timings.
   Present a bounded, filterable feed with case links.
4. **Investigation.** Use a dedicated incident route, keeping evidence,
   chronology, alternatives and conversation together without disrupting
   operator input on refresh. Preserve legacy links.
5. **Telemetry.** Inspect service links, view multiple aligned metrics and
   incident markers, search highlighted logs and filter by time. Keep detail
   actions reachable on small screens.
6. **History.** Page forecast history by outcome, group by day, quantify only
   observed outcomes, preserve pending and expired plans separately. Do not
   count telemetry loss as recovery.
7. **Polish and verify.** Dark mode, consistent local formatting, accessible
   controls, responsive layouts. Test remaining fresh/stale transitions,
   approval races, mobile navigation, cross-service links and live browser
   output against synthetic and existing registrations. Publish a French guide.
