"""Allowlisted aggregate records for the three frozen BGL protocols."""

import hashlib
import json
import math


def records(root):
    def load(path):
        raw = (root / path).read_bytes()
        return json.loads(raw), hashlib.sha256(raw).hexdigest()

    def record(experiment, name, split, digest, metrics, params, report, **tags):
        return dict(experiment=experiment, name=name, params=params,
                    tags=dict(protocol=experiment, split=split, data_engine="sqlite",
                              source_sha256=digest, **tags),
                    metrics={key: value for key, value in metrics.items()
                             if type(value) in (int, float) and math.isfinite(value)},
                    artifact=report)

    v1, digest = load("report.json")
    _, manifest = load("frozen_model_manifest.json")
    for name in ("rule", "structured", "hybrid"):
        values = v1["variants"][name]
        metrics = {key: values[key] for key in (
            "pr_auc_average_precision", "matched_episodes", "episodes_eligible", "episodes_total",
            "episode_recall_eligible", "episode_recall_all", "false_notifications",
            "false_notifications_per_location_day", "median_lead_seconds")}
        metrics["test_windows"] = v1["test_windows"]
        params = dict(threshold=values["threshold"], horizon_seconds=v1["horizon_seconds"],
                      model_manifest_sha256=manifest)
        yield record("bgl-v1", name, "test", digest, metrics, params,
                     dict(metrics=metrics, settings=params, period=v1["test_period"]), variant=name)

    v3, digest = load("early-warning/results.json")
    for name in ("rule", "structured", "recent"):
        values = v3["variants"][name]
        metrics = {key: values[key] for key in (
            "actionable", "episodes_covered", "episodes_total", "recall_covered", "recall_all",
            "non_actionable", "non_actionable_per_day", "late", "duplicate", "unmatched",
            "average_precision", "median_lead_seconds")}
        metrics["test_windows"] = v3["decisions"]
        params = dict(threshold=values["threshold"], min_lead_seconds=60, horizon_seconds=600,
                      model_manifest_sha256=v3["manifest_sha256"])
        yield record("bgl-v3", name, "retrospective-test", digest, metrics, params,
                     dict(metrics=metrics, settings=params, test_hashes=v3["test_input_sha256"]), variant=name)

    report, digest = load("v4-warning-quality/qwen-comparison.json")
    for split, panels in report["splits"].items():
        for name in ("complete", "case_control"):
            panel = panels[name]
            result = panel["completion"]
            status = result["status_counts"]
            metrics = dict(planned=result["planned"], attempted=result["attempted"],
                           valid=status["valid"], invalid=status["invalid"], unavailable=status["unavailable"],
                           timeout=status["timeout"], abstentions=result["abstentions"])
            if result["attempted_p50_p95"] is not None:
                metrics.update(zip(("latency_p50_seconds", "latency_p95_seconds"), result["attempted_p50_p95"]))
            if name == "complete":
                values = panel["invocation_matched"]["qwen"]
                for key in ("episodes_covered", "episodes_total", "actionable", "recall_covered",
                            "non_actionable_per_day"):
                    metrics[key] = values[key]
            else:
                metrics.update(panel["matched"]["qwen"])
            params = {key: report["runtime"][key] for key in ("model", "digest", "prompt_hash")}
            yield record("bgl-qwen", f"{split}-{name}", split, digest, metrics, params,
                         dict(metrics=metrics, settings=params, sample_type=name), panel=name)
