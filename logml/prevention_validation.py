"""Issue a simulation-only detector verdict from sealed clean and stressed splits."""

import argparse
from pathlib import Path
from time import perf_counter

import numpy as np
from threadpoolctl import threadpool_limits

from .prevention_detector import LEARNED, METHODS, VERSION, load_models, score
from .prevention_selection import BUDGET, NOOP, data, fit_inputs, measure
from .prevention_sim import SIZES, manifest, specs
from .v6_evidence import fingerprint, publish, read, sources, verify
from .worker_evaluate import score_quality


def stress(logs):
    kept = 0
    for i, row in enumerate(logs, 1):
        if i % 10 == 0 or 1800 <= row["event_time"] < 1980:
            continue
        kept += 1
        sample = dict(row)
        if kept % 7 == 0:
            sample["ingested_at"] += 120
        yield sample
        if kept % 11 == 0:
            yield dict(sample)


def paired_gain(candidate, baseline):
    pairs = np.array(candidate["pairs"])
    reference = np.array(baseline["pairs"])
    if pairs.shape != reference.shape or not np.array_equal(pairs[:, 0], reference[:, 0]):
        raise ValueError("Non-paired worker results")
    rng = np.random.default_rng(42)
    indices = rng.integers(len(pairs), size=(1000, len(pairs)))
    totals = pairs[:, 0][indices].sum(axis=1)
    gains = (pairs[:, 1] - reference[:, 1])[indices].sum(axis=1)
    valid = totals > 0
    return dict(seed=42, draws=1000, excluded=int((~valid).sum()),
                interval_95=np.percentile(gains[valid]/totals[valid], [2.5, 97.5]).tolist() if valid.any() else None)


def verdict(policy, results):
    reasons = []

    def passes(method):
        if method not in policy["qualified"]:
            reasons.append(f"{method}:not_prequalified")
            return False
        for name in ("test", "shift", "test_stress", "shift_stress"):
            arm = results[name][method]
            expected = SIZES[name.split("_")[0]] * (12 if name.startswith("shift") else 36)
            if (arm["runs"] != expected or arm["episodes"] < 20 or arm["non_useful_per_24h"] is None
                    or arm["non_useful_per_24h"] > BUDGET or arm["stale_notifications"]
                    or (not name.endswith("stress") and not arm["useful"])):
                reasons.append(f"{method}:{name}:insufficient_or_over_budget")
                return False
        return True

    selected = policy["selected"]
    name = selected["method"]
    if name == "observe_only":
        return NOOP, ["no_policy_within_budget"]
    if passes(name):
        if name == "rule":
            return selected, reasons
        interval = results["test"][name]["gain_vs_rule"]["interval_95"]
        if (interval and interval[0] > 0 and
                results["shift"][name]["recall"] >= results["shift"]["rule"]["recall"]):
            return selected, reasons
        reasons.append("learned_gain_not_established")
    if name != "rule" and passes("rule"):
        return policy["qualified"]["rule"]["policy"], reasons
    return NOOP, reasons


def evaluate_group(split, transform, fitted, policy):
    group, times = [], []
    for spec in specs():
        if spec.split != split:
            continue
        rows, truth = data(spec, transform)
        start = perf_counter()
        score(rows, fitted)
        times.append((perf_counter()-start)*1000)
        group.append((rows, truth))
    results = {}
    for method in METHODS:
        choice = policy["qualified"].get(method) or policy["diagnostic_only"].get(method)
        chosen = choice["policy"] if choice else NOOP
        stats = measure(group, chosen)
        stats["policy"] = chosen
        stats["diagnostic_only"] = method not in policy["qualified"]
        stats["quality"] = score_quality(group, method, fitted[0]["training_base_rate"])
        stats["stale_notifications"] = sum(
            r["data_status"] == "ready" and r["tick"] - r["heartbeat"] > 90
            for rows, _ in group for r in rows)
        results[method] = stats
    for method in METHODS:
        results[method]["gain_vs_rule"] = paired_gain(results[method], results["rule"])
    results["batch_inference_p50_p95_ms_per_run"] = np.percentile(times, [50, 95]).tolist()
    return results


def validation_inputs(fit):
    return dict(fit=verify(fit, fit_inputs()), code=sources("prevention_validation", "worker_evaluate"))


def verified_policy(fit, eligibility):
    if eligibility.name != "eligibility.json":
        raise ValueError("Unexpected eligibility file")
    inputs = validation_inputs(fit)
    verify(eligibility.parent, inputs)
    evidence = read(eligibility)
    frozen = read(fit / "report.json")
    selected, reasons = verdict(frozen["policy"], evidence["results"])
    if (evidence["scope"] != "simulation_only" or evidence["version"] != VERSION
            or evidence["fit"] != inputs["fit"] or evidence["policy_hash"] != fingerprint(frozen["policy"])
            or evidence["policy"] != selected or evidence["reasons"] != reasons
            or evidence["eligible"] != (selected["method"] != "observe_only")):
        raise ValueError("Eligibility and frozen policy disagree")
    return evidence


def evaluate(fit, out):
    inputs = validation_inputs(fit)

    def build(_):
        archive = read(fit / "report.json")
        if read(fit / "tapes.json") != manifest():
            raise ValueError("Changed tapes")
        policy = archive["policy"]
        fitted = load_models(fit)
        results = {}
        for split in ("test", "shift"):
            results[split] = evaluate_group(split, None, fitted, policy)
            results[split+"_stress"] = evaluate_group(split, stress, fitted, policy)
        selected, reasons = verdict(policy, results)
        display = {m: all(results[s][m]["quality"]["probability_display_allowed"] for s in ("test", "shift"))
                   for m in LEARNED}
        return dict(scope="simulation_only", version=VERSION, fit=inputs["fit"], policy=selected, reasons=reasons,
                    policy_hash=archive["policy_hash"], eligible=selected["method"] != "observe_only",
                    probability_display=display, results=results)

    with threadpool_limits(limits=2):
        publish(out, inputs, build, "eligibility.json")
    return verified_policy(fit, out / "eligibility.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["evaluate"])
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.fit, args.out)
    print(report["policy"], report["reasons"], report["probability_display"])
    for split, rows in report["results"].items():
        print(split, [(m, rows[m]["useful"], rows[m]["episodes"], rows[m]["non_useful_per_24h"]) for m in METHODS])
