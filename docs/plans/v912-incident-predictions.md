# V9.1.2 — One row per incident and visible prediction sources

Baseline `83e47a9`. Operator change before the V9.2 platform work.

1. Combine active and recovered cases in one filterable list. Preserve each
   expansion by incident ID across refresh, insertion and recovery. Keep the
   detailed investigation and scoped decision links. Support keyboard and mobile.
2. Record the first adverse observation, confirmation condition, contemporaneous
   evidence and recovery progress for new cases. Show observed timestamps,
   thresholds, reasons, proposed checks, plan and actual recovery separately.
   Leave unavailable historical context unknown; never infer a fix from recovery.
3. Freeze relevant pre-alert forecasts before the first adverse observation.
   No future score, cross-service association, or replacement of measured values
   with probabilities. Keep generic projections, reviewed deviations and
   authenticated shop model outputs distinct. Keep offline models off the live path.
4. Compare V7 and V7.5 on the same synthetic FIFO workload using their verified
   models and original feature builders. Use the first `pilot02` test recipe for
   `rising_demand`, repeat 0. Show raw margins, calibrated estimates, seconds
   and anomaly indices in their native scales. Keep BGL separate. No fitting,
   threshold tuning, intervention, private data export or modification of seals.
5. Verify persistence, attribution, absent data, authenticated boundaries, UI
   refresh and browser layouts. Document in French and run the console regressions.
