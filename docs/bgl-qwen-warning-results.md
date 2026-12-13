# BGL warning quality and Qwen shadow comparison

This experiment forecasts BGL annotations, using only logs from before each decision. An annotated episode is the reference for scoring; `FATAL` is a log level. Neither establishes an application crash.

## Why the dashboard had 12 critical lines and nine alarms

The default clip has 23 `INFO` and 12 `FATAL` lines. Nine of those `FATAL` lines also carry a source annotation and form nine BGL episodes. The other three lines are still genuine `FATAL` observations.

The severity rule emitted five simulated review requests near the end of the clip. The last three reused exactly the same log IDs as the second request. The replay had no observed onset after any of these five requests, and none helped anticipate the nine earlier episodes. The final two requests are right-censored: the clip ends before their full ten-minute horizons elapse. The dashboard groups the four emissions with the same evidence, while retaining all five raw requests.

## Notification policies

| Rule variant | Validation: emissions / actionable | Retrospective test: emissions / actionable | Retrospective non-actionable per location-day |
| --- | ---: | ---: | ---: |
| Existing 5-minute cooldown | 2,970 / 2 | 1,370 / 23 | 0.217 |
| 10-minute cooldown | 1,495 / 0 | 700 / 23 | 0.109 |
| 15-minute cooldown (validation choice) | 1,026 / 2 | 477 / 16 | 0.074 |
| 5-minute cooldown + new severity event | 562 / 0 | 451 / 22 | 0.069 |

**Keep the existing live rule.** The 15-minute choice met the validation gate, but it missed seven additional actionable episodes on the retrospective test. Choosing 10 minutes now because of the test result would tune on the test. Also, 902 of the existing rule’s 1,330 unmatched retrospective notifications had no new qualifying line since the previous notification; the strict evidence gate removed both successful validation warnings. UI grouping reduces repetition for the operator without rewriting the measured decisions.

Reproduce the audit and numeric comparison:

```powershell
python -m logml.warning_quality audit
python -m logml.warning_quality policies
```

Machine-readable audit, policy selection, and episode lead differences are in [`artifacts/logml/v4-warning-quality/`](../artifacts/logml/v4-warning-quality/).

## Local model comparison

Qwen reads a bounded subset of each causal log window, ranks evidence, then makes a separate structured forecast. It runs in the full Kafka replay as an experimental result alongside the existing models. Its outputs never trigger simulated reviews. The CPU-budgeted offline benchmark uses paired location-days and a separately labelled case/control diagnostic. Only the former supports a false-warning rate per day. Failures, abstentions and skipped or late live results are accounted for separately.

```powershell
python -m pip install -r requirements-bgl-qwen.txt
ollama list
python -m logml.qwen_agents smoke --repeat 10
python -m logml.qwen_benchmark compare --artifacts artifacts/logml --max-hours 4
```

The comparison persists `qwen-panels.json`, `qwen-decisions.jsonl` and `qwen-comparison.{json,md}`. Re-running `compare` in the same output directory resumes the same panels and uses the journaled decisions.

The local CPU smoke produced **10/10 valid responses** with the Q4_K_M `qwen3.5:4b` tag: **68.2 s median**, **80.6 s p95** for both roles combined. Ollama reported **100% CPU**, context **4096**. Synthetic smoke results verify the integration and timings; all ten returned `warn`, so they are not evidence of warning quality.

The real BGL comparison finished all **56/56 scheduled keys** in **53 min 15 s**. Only **14/56 responses were valid**; the other 42 failed evidence-ID validation. There were no timeouts or transport failures. The valid results comprised nine `no_warning` and five `warn`.

| Panel | Valid / attempted | Attempted p50 / p95 | Offline finding |
| --- | ---: | ---: | --- |
| Validation, complete location-days | 9 / 16 | 42.7 / 104.3 s | Qwen emitted 3 non-actionable warnings; the numeric comparators emitted none. |
| Retrospective test, complete location-days | 1 / 16 | 58.0 / 94.2 s | Qwen emitted 1 non-actionable warning; the numeric comparators emitted none. |
| Validation, diagnostic cases/controls | 1 / 12 | 49.3 / 62.3 s | Qwen warned on 0/6 positive cases and had no valid response on any control. |
| Retrospective test, diagnostic cases/controls | 3 / 12 | 54.3 / 84.2 s | Qwen warned on 1/6 positive cases and had no valid response on any control. The rule warned on 1/6 cases and 1/6 controls. |

Neither complete panel contained covered episodes, so recall is undefined on those samples. In the full retrospective split, the invocation schedule alone leaves **74 of 78** covered episodes with at least one scheduled decision at actionable lead; that is availability of inputs, not Qwen recall. No valid control response in the diagnostic means we cannot infer low false-positive rates from zero control warnings. **Keep Qwen experimental:** the CPU results do not justify replacing the rule or treating its answers as dependable. On a new development run, inspect the evidence-ID failure mode before freezing and re-evaluating a revised workflow; preserve this comparison as-is.

## Real Kafka browser verification

These measurements used the original latest-window scheduler. The current full replay instead queues the first scoring tick after each new log and drains that queue after Kafka finishes (33 windows for the 35-line clip). The sealed offline comparison still uses its original schedule.

- Both buttons consumed **35/35 logs** and produced **773** numeric scoring decisions. Retained scores and per-log decisions agreed within `1e-6`. The quick mode did not initialize Qwen.
- The default full replay scheduled 97 Qwen windows. Ninety were replaced by newer pending windows; five executed, one expired before execution, and one pending window was cancelled at replay end. All five responses arrived after their live deadline; one passed evidence validation (54.3 s), and four failed it. The panel retained the valid response as historical.
- On the separately paced `progression` replay, Qwen returned a validated decision in **42.5 s**, while Kafka was still replaying and before the decision’s replay deadline. This verifies the live path, not model accuracy. The model’s rationale is an experimental explanation, not a confirmed diagnosis.
- Chrome verified mode recovery on refresh, stop/restart in both modes, mobile and desktop layouts, and no console errors. Detailed evidence: [`live-verification.json`](../artifacts/logml/v4-warning-quality/live-verification.json).

## RTX 4060 rerun

No RTX 4060 is present on the CPU verification machine. On the GPU host, copy the frozen BGL artifacts, V4 sources, `policy-selection.json`, and sealed `qwen-panels.json`. Start local Ollama and verify the model digest before comparing. A different digest or changed context length is a distinct run.

```powershell
nvidia-smi
ollama --version
ollama list
(Invoke-RestMethod http://127.0.0.1:11434/api/tags).models |
    Where-Object { $_.name -eq 'qwen3.5:4b' } |
    Select-Object name,digest,details
python -m logml.qwen_agents smoke --repeat 10 --output artifacts/logml/v4-warning-quality/rtx4060/smoke.json
ollama ps
nvidia-smi
python -m logml.qwen_benchmark compare --artifacts artifacts/logml --max-hours 4 `
    --smoke artifacts/logml/v4-warning-quality/rtx4060/smoke.json `
    --reuse-panels artifacts/logml/v4-warning-quality/qwen-panels.json `
    --output artifacts/logml/v4-warning-quality/rtx4060
```

Use the same `4096` context, 4B digest, graph prompts and panel keys. Record the initial smoke latency, warm p50/p95, VRAM observed during inference, Ollama’s processor split, completion and valid outputs. Then run **Tester les modèles** and **Tester les modèles + agents Qwen** as described in the [Kafka demo guide](demo-kafka.md) and compare live completions and expired windows on the same replay clock. Preserve the CPU reports separately.
