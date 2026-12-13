# BGL early-warning experiment

## Protocol

- Forecast the next BGL alert onset within ten minutes using logs strictly before each one-minute decision. Evaluation excludes decisions during a labelled episode. A warning earns credit once per episode and only if it leads the onset by at least 60 seconds.
- The rule and both logistic models use the same eligible decisions and a five-minute cooldown. Thresholds are chosen on validation using a ceiling of one non-actionable warning per monitored location-day. Late, duplicate, and unmatched warnings all count against that ceiling.
- The test period was already published in V1. This is a **retrospective comparison**, and its eligibility and lead-time rules differ from the original V1 benchmark. No threshold is adjusted on this period.

## Results and decision

**Keep the severity rule.** The model that adds 5-minute log counts led on validation (11 actionable episodes out of 90, versus 2 for the rule), but it detected fewer episodes and produced more non-actionable warnings on the retrospective test.

Training used 2,751,557 eligible decisions. Validation used 177,304. The retrospective test had 379,241 eligible decisions, of which 510 preceded a future episode in the forecast horizon. Of 1,592 episodes, 78 (4.90%) had a decision at least 60 seconds before onset.

| Variant | Actionable warnings / covered episodes | Covered episodes missed | Recall across all episodes | Median lead | Late / duplicate / unmatched | Non-actionable per location-day | Average precision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 30-minute severity rule | **23/78 (29.49%)** | 55 | **1.44%** | 371 s | 1 / 16 / 1,330 | **0.217** | **0.00920** |
| Structured logistic regression, 30 minutes | 0/78 (0%) | 78 | 0% | — | 3 / 0 / 2,811 | 0.453 | 0.00305 |
| Logistic regression, 30 + 5 minutes | 3/78 (3.85%) | 75 | 0.19% | 135 s | 0 / 0 / 2,288 | 0.368 | 0.00363 |

The selected model's covered-episode recall was **25.64 percentage points lower** than the rule's. The paired bootstrap over BGL locations gave a 95% percentile interval of **−35.20 to −15.66 percentage points** (40 contributing locations, 1,000 resamples). All three policies stayed below the ceiling of one non-actionable warning per location-day. The learned model did not clear the relative comparison with the rule. Limited precursor coverage also means the rule missed most episodes, so this is not a reliable failure detector.

The frozen manifest, machine-readable results, and warning trace are in [`artifacts/logml/early-warning/`](../artifacts/logml/early-warning/).

## Fresh-score replay

Run `python -m logml.early_warning replay --artifacts artifacts/logml --scenario artifacts/demo/scenario.json` to emit fresh JSONL scores. The 35-line demo clip produced 773 scoring decisions through the final tick. All 773 matched batch scoring within `1e-6`. At the clip's comparison tick (24 November 2005, 00:13 UTC), the candidate scored 0.0961, below its frozen threshold of 0.9253; the early hybrid warning displayed in the V1 dashboard belongs to the previous model.

## Application failure readiness

**`APPLICATION_FAILURE_DATA_NOT_READY`** — The workspace contains the BGL archive, parsed BGL events and reference episodes, a Kafka replay scenario, and application design documents. No independently labelled application failure runs were found. The BGL results measure future alert-episode warnings only.

1. Confirm the target application and failure mode with the project owner. The candidate in [SPEC-v3](../SPEC-v3.md) is a containerized OCR worker that can run out of memory under document-processing load.
2. Collect both healthy and failed runs. Record OOM evidence from the container runtime and service availability from an independent probe; join observations by run and worker instance. An OCR subprocess failure, exit code alone, or manual stop does not confirm a worker OOM.
3. Capture pre-admission application logs: candidate page pixels, active pages and concurrency, and arrival/completion rates. Keep runtime truth outside the predictor and group related seeds/workloads in the same development, validation, or test partition.
4. Measure the lead time an intervention needs, then freeze the forecast horizon and false-warning budget on development and validation. Test prediction first. In a separate matched-run admission-limit experiment, measure both survival and completed jobs.
