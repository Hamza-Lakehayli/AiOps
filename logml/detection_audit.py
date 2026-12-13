"""Read-only reconciliation of published BGL and V5 evidence."""

import argparse
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from statistics import median

from .v6_evidence import digest, publish, read, sources
from .windows import json_rows
from .worker_models import rule_scores

BASELINE = {
    "logml/report.json": "956ae7c6c55f34bd70d92bf9fcfa36cbb31114e7570b5b71288d929c7ade5985",
    "logml/frozen_model_manifest.json": "9b1947ba4d85a48328d78f97ae15b7a07610509ad44fbbbb9a6de0119160b0ea",
    "logml/early-warning/manifest.json": "389d6a291c15888b89ab2d0112754507eb4bfc0b2ea77d7d1d211ca6b5da09b3",
    "logml/early-warning/results.json": "acb42b5f9f2b1f473241df1f962b90944646ca88369d6d7d5da4f181e6cd8d83",
    "logml/v4-warning-quality/qwen-comparison.json": "14adb78f3c0a4a5b77077b673637f13bfdcc59e1e399775741a2ccce1bab97c5",
    "logml/v4-warning-quality/qwen-panels.json": "a90a5197f8ed376e0828a762c8c43b4ec64c19ede44dd3ba06c5c3869717ff22",
    "worker-v5/seal.json": "bdae5844c511b0f8b2b5d027de446d94d6c681de91c63e185d8f1a2880a938f1",
    "demo/scenario.json": "a18c283b18f4f0692cf1ae53458ca928a1df701502acc5f1f77041e59e26069d",
}


def check_files(root, files):
    for name, expected in files.items():
        if digest(root / name) != expected:
            raise ValueError(f"Changed frozen input: {name}")


def verify_baseline(root=Path("artifacts")):
    check_files(root, BASELINE)
    v1 = read(root / "logml/frozen_model_manifest.json")
    check_files(root / "logml", {model["file"]: model["sha256"] for model in v1["models"].values()})
    v3 = read(root / "logml/early-warning/results.json")
    check_files(root / "logml/early-warning", {v3["warning_trace"]: v3["warning_trace_sha256"],
                                               "manifest.json": v3["manifest_sha256"]})
    check_files(root / "logml", v3["test_input_sha256"])
    seal = read(root / "worker-v5/seal.json")
    check_files(root / "worker-v5", seal["files"])
    check_files(Path(__file__).parent, seal["sources"])


def ratio(a, b):
    return a / b if b else None


def next_episode(tick, episodes):
    for episode in episodes:
        if episode["onset"] <= tick < episode["end"]:
            return "ongoing", None
        if tick < episode["onset"]:
            return "future", episode["onset"]
    return "none", None


def attribution(ready, emitted, truth):
    episodes = truth["episodes"]
    possible = set()
    physical = set()
    for tick in ready:
        physical.update(e["onset"] for e in episodes if 120 <= e["onset"] - tick <= 600)
        _, onset = next_episode(tick, episodes)
        if onset is not None and 120 <= onset - tick <= 600:
            possible.add(onset)
    counts = Counter()
    matched, leads = set(), []
    for tick in emitted:
        status, onset = next_episode(tick, episodes)
        if status == "ongoing":
            counts["ongoing"] += 1
        elif onset is None or onset > tick + 600:
            counts["unmatched" if tick + 720 <= truth["observed_until"] else "censored"] += 1
        elif onset in matched:
            counts["repeated"] += 1
        elif onset - tick < 120:
            counts["late"] += 1
        else:
            matched.add(onset)
            leads.append(onset - tick)
            counts["useful"] += 1
    return dict(episodes=len(episodes), ready_tick=len(physical), opportunity=len(possible),
                counts=dict(counts), leads=leads)


def worker_audit(root):
    manifest = read(root / "corpus/manifest.json")
    report = read(root / "report.json")
    seeds = defaultdict(set)
    for spec in manifest["runs"]:
        seeds[spec["split"]].add(spec["seed"])
    summary = {}
    for split in ("test", "generalization"):
        refs = {r["run_id"]: r for r in json_rows(root / "corpus" / split / "truth.jsonl")}
        summary[split] = dict(refs=refs, methods=defaultdict(Counter), status=Counter(), leads=defaultdict(list))
    for key, group in groupby(json_rows(root / "decisions.jsonl"), key=lambda x: (x["split"], x["run_id"])):
        split, run_id = key
        if split not in summary:
            continue
        target = summary[split]
        truth = target["refs"].pop(run_id)
        rows = list(group)
        target["status"].update(row["data_status"] for row in rows)
        ready = [row["tick"] for row in rows if row["data_status"] == "ready"]
        trend = list(rule_scores([dict(tick=r["tick"], features=r["measurements"]) for r in rows]))
        for method, trial in report["selection"]["diagnostic"].items():
            emitted = []
            for row, (_, eligible) in zip(rows, trend, strict=True):
                score = row["methods"][method]["raw_score"]
                if score is None or (emitted and row["tick"] - emitted[-1] < 300):
                    continue
                if (eligible and score > trial["threshold"]) if method == "rule" else score >= trial["threshold"]:
                    emitted.append(row["tick"])
            result = attribution(ready, emitted, truth)
            target["leads"][method].extend(result.pop("leads"))
            target["methods"][method].update(result.pop("counts"))
            target["methods"][method].update(result)
    for split, target in summary.items():
        if target.pop("refs"):
            raise ValueError("Missing V5 decision trace")
        for method, leads in target.pop("leads").items():
            stats = target["methods"][method]
            stats["median_lead_s"] = median(leads) if leads else None
            stats["recall_opportunity"] = ratio(len(leads), stats["opportunity"])
            stats["recall_all"] = ratio(len(leads), stats["episodes"])
    return dict(verdict=report["verdict"], distinct_seeds={k: len(v) for k, v in seeds.items()},
                diagnostic_only=summary)


def audit(out, root=Path("artifacts")):
    verify_baseline(root)

    def build(_):
        v1 = read(root / "logml/report.json")
        v3 = read(root / "logml/early-warning/results.json")
        qwen = read(root / "logml/v4-warning-quality/qwen-comparison.json")
        panels = {}
        for split, data in qwen["splits"].items():
            for panel in ("complete", "case_control"):
                counts = data[panel]["completion"]
                panels[f"{split}/{panel}"] = dict(**counts, expired=None,
                    failed=counts["attempted"] - counts["status_counts"]["valid"])
        for result in v3["variants"].values():
            result["useful_precision"] = ratio(result["actionable"], result["warnings"])
        return dict(target="episode onset, not log severity", v1=v1["variants"], v3=v3["variants"],
                    bgl_unscored_time=None, qwen_offline=panels, v5=worker_audit(root / "worker-v5"))

    return publish(out, dict(baseline=BASELINE, code=sources("detection_audit")), build, "audit.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["audit"])
    parser.add_argument("--out", type=Path, required=True)
    results = audit(parser.parse_args().out)
    print("Rule V3:", results["v3"]["rule"]["actionable"], results["v3"]["rule"]["episodes_covered"])
    for name, split in results["v5"]["diagnostic_only"].items():
        print(name, dict(split["methods"]["rule"]))
