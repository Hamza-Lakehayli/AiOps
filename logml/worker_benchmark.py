"""Run the sealed V5 worker experiment without Kafka or Ollama."""

import argparse
import hashlib
import json
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

from threadpoolctl import threadpool_limits

from .worker_evaluate import decisions, evaluate, paired_bootstrap, publication_verdict, score_quality, select_policy
from .worker_features import FEATURE_VERSION, HORIZON, MIN_LEAD, STEP, WARMUP, WINDOWS, evaluation_label, iter_tick_inputs
from .worker_models import METHODS, MODEL_VERSION, fit_models, score_rows
from .worker_sim import FAMILIES, SPLITS, build_corpus
from .worker_truth import CONFIRMATION_SECONDS

TARGET = "simulated_worker_stall_10m"
PROBABILITY_LABEL = "risque de blocage simulé dans les 10 min, pour ce corpus"
SOURCES = ("worker_truth.py", "worker_sim.py", "worker_features.py", "worker_models.py",
           "worker_evaluate.py", "worker_benchmark.py")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False, ensure_ascii=False) + "\n", encoding="utf-8")


def index_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def read_split(directory, split, run_manifest, *, replay=False):
    folder = directory / split
    logs = groupby(index_jsonl(folder / "logs.jsonl"), key=lambda row: (row["run_id"], row["instance_id"]))
    for (key, observations), truth in zip(logs, index_jsonl(folder / "truth.jsonl"), strict=True):
        if key != (truth["run_id"], truth["instance_id"]):
            raise ValueError(f"Mismatched reference in {split}: {key}")
        bounds = run_manifest[key[0]]
        start, end = bounds["observed_from"], bounds["observed_until"]
        if (start, end) != (truth["observed_from"], truth["observed_until"]):
            raise ValueError(f"Reference and manifest bounds differ: {key}")
        logs_for_run = list(observations)
        rows = list(iter_tick_inputs(logs_for_run, start=start, end=end, replay=replay))
        for row in rows:
            row["label"], row["label_status"] = evaluation_label(row["tick"], truth)
        yield rows, truth


def score_group(group, fitted):
    for rows, _ in group:
        for row, scores in zip(rows, score_rows(rows, fitted), strict=True):
            row["scores"] = scores
    return group


def trace(rows, key, thresholds, publication, quality):
    output = {method: list(decisions(rows, method, thresholds[method])) for method in METHODS}
    for index, row in enumerate(rows):
        measurements = row["features"]
        yield dict(run_id=key[0], instance_id=key[1], tick=row["tick"], target=TARGET, version=MODEL_VERSION,
                   data_status=row["data_status"], observed_severity=None,
                   decision="observe" if publication == "observe_only" else output[publication][index],
                   measurements=measurements,
                   methods={method: dict(raw_score=row["scores"][method], threshold=thresholds[method],
                                         probability=row["scores"]["probabilities"][method]
                                         if quality[method]["probability_display_allowed"] else None,
                                         counterfactual_decision=output[method][index])
                            for method in METHODS})


def source_hashes():
    return {name: digest(Path(__file__).with_name(name)) for name in SOURCES}


def run_experiment(output):
    output = Path(output)
    sources = source_hashes()
    if output.exists():
        seal = json.loads((output / "seal.json").read_text(encoding="utf-8"))
        if seal["sources"] != sources or any(digest(output / name) != value for name, value in seal["files"].items()):
            raise ValueError("Output already exists with different inputs or results; choose a new --out directory")
        return json.loads((output / "report.json").read_text(encoding="utf-8"))
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{output.name}-", dir=output.parent) as directory, threadpool_limits(limits=2):
        staging = Path(directory) / "result"
        corpus = staging / "corpus"
        manifest = build_corpus(corpus)
        run_manifest = {run["run_id"]: run for run in manifest["runs"]}
        corpus_hashes = {"manifest.json": digest(corpus / "manifest.json")}
        corpus_hashes.update({f"{split}/{name}": digest(corpus / split / name) for split in SPLITS
                              for name in ("logs.jsonl", "truth.jsonl")})
        protocol = dict(feature_version=FEATURE_VERSION, step_s=STEP, warmup_s=WARMUP, windows_s=WINDOWS,
                        horizon_s=HORIZON, min_lead_s=MIN_LEAD, confirmation_s=CONFIRMATION_SECONDS)
        write_json(staging / "protocol.json", dict(protocol=protocol, inputs=corpus_hashes, sources=sources))
        train, calibration, policy = (list(read_split(corpus, split, run_manifest)) for split in SPLITS[:3])
        fitted = fit_models([row for rows, _ in train for row in rows],
                            [row for rows, _ in calibration for row in rows],
                            calibration_stall_runs=sum(bool(truth["episodes"]) for _, truth in calibration),
                            provenance={name: digest_value for name, digest_value in corpus_hashes.items()
                                        if name.startswith(("train/", "calibration/"))})
        write_json(staging / "models.json", fitted[3])
        score_group(policy, fitted)
        selection = select_policy(policy)
        thresholds = {name: trial["threshold"] if trial else None for name, trial in selection["selected"].items()}
        # Publish a policy-only diagnostic even when every threshold misses the budget.
        diagnostic = {method: min(attempts, key=lambda trial: (
            trial["metrics"]["non_useful_per_24h"], -trial["metrics"]["anticipated"], -trial["threshold"]),
            default=None) for method, attempts in selection["candidates"].items()}
        selection["diagnostic"] = diagnostic
        rule_reference = selection["selected"]["rule"] or diagnostic["rule"]
        selection["rule_reference"] = rule_reference
        selection["policy_input_sha256"] = {name: value for name, value in corpus_hashes.items() if name.startswith("policy/")}
        write_json(staging / "policy.json", selection)
        # Test values are opened only after the model and policy evidence has been written.
        groups = dict(train=score_group(train, fitted), calibration=score_group(calibration, fitted), policy=policy)
        for split in ("test", "generalization"):
            groups[split] = score_group(list(read_split(corpus, split, run_manifest)), fitted)
        family_classes = {family: dict(stall=0, no_stall=0) for family in FAMILIES}
        results = {}
        for split, group in groups.items():
            for _, truth in group:
                family = run_manifest[truth["run_id"]]["family"]
                family_classes[family]["stall" if truth["episodes"] else "no_stall"] += 1
            results[split] = {method: dict(metrics=evaluate(group, method, thresholds[method]),
                                           quality=score_quality(group, method, fitted[3]["train_base_rate"]),
                                           diagnostic=evaluate(group, method, diagnostic[method]["threshold"])
                                           if diagnostic[method] else None)
                              for method in METHODS}
            results[split]["rule_reference"] = evaluate(group, "rule", rule_reference["threshold"])
        candidate = selection["candidate"]
        comparisons = {}
        for split in ("test", "generalization"):
            group = groups[split]
            method = "rule" if candidate == "observe_only" else candidate
            threshold = thresholds.get(candidate)
            comparison = paired_bootstrap(group, method, threshold, rule_reference["threshold"])
            baseline = results[split]["rule_reference"]
            anticipated = results[split][candidate]["metrics"]["anticipated"] if candidate in METHODS else 0
            comparison["point_gain"] = ((anticipated - baseline["anticipated"]) / baseline["episodes"]
                                        if baseline["episodes"] else None)
            comparisons[split] = comparison
        verdict = publication_verdict(candidate, {method: results["test"][method]["metrics"] for method in METHODS},
                                      comparisons["test"])
        display = {method: results["test"][method]["quality"] for method in METHODS}
        report = dict(target=TARGET, probability_label=PROBABILITY_LABEL, protocol=protocol,
                      input_sha256=corpus_hashes, policy_sha256=digest(staging / "policy.json"),
                      runs=len(run_manifest), families=family_classes, models=fitted[3], selection=selection,
                      results=results, verdict=verdict, alerts_allowed=verdict != "observe_only", bootstrap=comparisons,
                      probability_display={method: display[method]["probability_display_allowed"] for method in METHODS})
        write_json(staging / "report.json", report)
        write_traces(staging, corpus, groups, thresholds, verdict, display, fitted, run_manifest)
        files = {path.relative_to(staging).as_posix(): digest(path) for path in sorted(staging.rglob("*")) if path.is_file()}
        write_json(staging / "seal.json", dict(sources=sources, files=files))
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        staging.rename(output)
    return report


def write_traces(staging, corpus, groups, thresholds, verdict, display, fitted, run_manifest):
    with (staging / "decisions.jsonl").open("w", encoding="utf-8", newline="\n") as stream:
        for split, group in groups.items():
            for rows, truth in group:
                key = truth["run_id"], truth["instance_id"]
                stream.writelines(json.dumps(dict(split=split, **row), allow_nan=False) + "\n"
                                  for row in trace(rows, key, thresholds, verdict, display))
    examples, references = {}, {}
    for (rows, truth), (replayed, replay_truth) in zip(
        groups["test"], read_split(corpus, "test", run_manifest, replay=True), strict=True
    ):
        key = truth["run_id"], truth["instance_id"]
        assert truth == replay_truth
        score_group([(replayed, truth)], fitted)
        recorded = list(trace(rows, key, thresholds, verdict, display))
        recreated = list(trace(replayed, key, thresholds, verdict, display))
        if recorded != recreated:
            raise ValueError(f"Online/offline trace mismatch: {key}")
        case = "stall" if truth["episodes"] else "no_stall"
        examples.setdefault(case, recreated)
        references.setdefault(case, truth)
        workload = run_manifest[key[0]]
        if case == "no_stall" and workload["capacity"] == "brief" and "benign_recovery" not in examples:
            start = workload["perturbation_start"] - 180
            peak = next((row["tick"] for row in recreated if start <= row["tick"] <= start + 260
                         and (row["measurements"] or {}).get("queue_depth", 0) > 0), None)
            if peak is not None and any(row["tick"] > peak and (row["measurements"] or {}).get("queue_depth") == 0
                                        for row in recreated):
                examples["benign_recovery"] = recreated
                references["benign_recovery"] = truth
    write_json(staging / "replay.json", dict(split="test", parity_runs=len(groups["test"]), examples=examples))
    write_json(staging / "replay-reference.json", references)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run",))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = run_experiment(args.out)
    print(json.dumps(dict(output=str(args.out), runs=report["runs"], candidate=report["selection"]["candidate"],
                          verdict=report["verdict"], alerts_allowed=report["alerts_allowed"])))


if __name__ == "__main__":
    main()
