"""Sealed matched-cohort study. Observation-only runs measure enforcement, not efficacy."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from threadpoolctl import threadpool_limits

from .prevention_detector import load_models, score, snapshots
from .prevention_loop import run_arm
from .prevention_metrics import aggregate, bootstrap_indices, interval, outcome, pair
from .prevention_policy import ARMS, DELAY, LEASE, LIMIT, SPACING, Authority
from .prevention_selection import Notifications
from .prevention_sim import Spec, make_tape, manifest, specs
from .v6_evidence import fingerprint, publish, read, sources, verify, write


def protocol(fit, eligibility):
    authority = Authority(fit, eligibility)
    return dict(authority=authority.identity, fit=verify(fit), test=verify(eligibility.parent),
                code=sources("prevention_agent", "prevention_policy", "prevention_loop",
                             "prevention_metrics", "prevention_benchmark"),
                arms=ARMS, diagnostic="reactive", delay=DELAY, lease=LEASE, limit=LIMIT,
                spacing=SPACING, reserve_units=12, primary="any_confirmed_stall", duty=.1,
                restricted_limit=1.05, draws=1000, seed=42, records=manifest(True))


def acceptable(base, arm):
    return (base["stalled_runs"] >= 20 and arm["early_avoided"]["interval_95"][0] > 0
            and arm["pairs"]["induced"] == 0 and arm["stalled_s"] <= base["stalled_s"]
            and arm["completed"] >= base["completed"] and arm["pending"] <= base["pending"]
            and arm["restricted_p50_p95"][1] <= 1.05*base["restricted_p50_p95"][1] and arm["duty"] <= .1)


def summarize(group, enabled):
    indices = bootstrap_indices([row["family"] for row in group])
    results = {arm: aggregate([row["arms"][arm] for row in group], indices) for arm in ARMS}
    base, agent = results["passive"], results["feedback"]
    for arm in ARMS:
        results[arm]["passes"] = enabled and acceptable(base, results[arm])
    comparisons = {}
    for other in ("fixed", "reactive"):
        reference = results[other]
        gains = {k: interval([r["arms"]["feedback"]["pair"][k]-r["arms"][other]["pair"][k]
                              for r in group], indices) for k in ("net", "early_net")}
        lost = sum(r["arms"][other]["pair"]["kind"] == "early" and
                   r["arms"]["feedback"]["pair"]["kind"] != "early" for r in group)
        cheaper = (reference["reserve_s"] > 0 and agent["reserve_s"] <= .9*reference["reserve_s"]
                   and not lost and agent["stalled_s"] <= reference["stalled_s"]
                   and agent["completed"] >= reference["completed"]
                   and agent["restricted_p50_p95"][1] <= reference["restricted_p50_p95"][1])
        comparisons[other] = dict(**gains, lost_early=lost, cheaper=cheaper,
                                  wins=enabled and (gains["early_net"]["interval_95"][0] > 0 or cheaper))
    return dict(runs=len(group), arms=results, comparisons=comparisons)


def decision(groups, enabled):
    if not enabled:
        return "not_eligible"
    if any(g["arms"]["passive"]["stalled_runs"] < 20 for g in groups.values()):
        return "inconclusive"
    if all(g["arms"]["feedback"]["passes"] and all(not g["arms"][k]["passes"] or c["wins"]
           for k,c in g["comparisons"].items()) for g in groups.values()):
        return "feedback_lab_only"
    if all(g["arms"]["fixed"]["passes"] for g in groups.values()):
        return "prefer_fixed_lab_only"
    return "retain_shadow"


def trace(trial, diagnostic, fitted):
    # Post-run diagnostic only. A disabled detector never issues an alert to the agent.
    if diagnostic:
        notices = Notifications(diagnostic)
        rows = score(snapshots(trial.state.logs), fitted, methods=[diagnostic["method"]])
        for frame, row in zip(trial.frames, rows, strict=True):
            frame["diagnostic"] = row["scores"].get(diagnostic["method"])
            frame["diagnostic_crossing"] = notices.emit(row)
    return dict(frames=trial.frames, events=trial.events, truth=trial.state.truth())


def replay(spec, authority, fitted, diagnostic, cancelled=lambda: False):
    tape = make_tape(spec)
    with TemporaryDirectory() as folder, threadpool_limits(limits=1):
        return {arm: trace(run_arm(tape, arm, authority, fitted, Path(folder)/arm, cancelled), diagnostic, fitted)
                for arm in ("passive", "feedback")}


def run(fit, eligibility, out):
    inputs = protocol(fit, eligibility)
    authority = Authority(fit, eligibility)
    enabled = authority.enabled
    diagnostic = None if enabled else read(fit / "report.json")["policy"]["selected"]
    # Commit protocol and all tape hashes before observing a single outcome.
    lock = out.with_name(out.name+"-protocol")
    publish(lock, inputs, lambda _: dict(protocol=fingerprint(inputs)))

    def build(stage):
        records = inputs["records"]
        if (Counter(r["split"] for r in records) != {"primary":360, "shift":120}
                or len({r["tape"] for r in records}) != 480 or len({r["seed"] for r in records}) != 480
                or min(r["seed"] for r in records) < 220000
                or {r["seed"] for r in records} & {s.seed for s in specs()}):
            raise ValueError("Invalid intervention cohort")
        fitted = load_models(fit)
        groups = {"primary": [], "shift": []}
        examples = dict(positive=None, adverse=None, benign=None)
        wall = Counter()
        with (stage/"pairs.jsonl").open("w", encoding="utf-8", newline="\n") as pairs, \
                (stage/"ledger.jsonl").open("w", encoding="utf-8", newline="\n") as ledger, \
                TemporaryDirectory() as folder:
            for record in sorted(records, key=lambda r:r["tape"]):
                spec = Spec(**{k:v for k,v in record.items() if k != "tape"})
                tape = make_tape(spec)
                if tape.digest != record["tape"]:
                    raise ValueError("Tape drift")
                trials, arms = {}, {}
                for arm in ARMS:
                    path = Path(folder)/f"{spec.seed}-{arm}"
                    trial = run_arm(tape, arm, authority, fitted, path)
                    trials[arm] = trial
                    wall[arm] += trial.seconds
                    ledger.write(path.read_text(encoding="utf-8"))
                    row = outcome(tape, trial)
                    arms[arm] = row
                    row["pair"] = pair(arms["passive"], row)
                    if arm == "shadow" or not enabled:
                        if row["activations"] or row["reserve_s"] or trial.state.transitions != trials["passive"].state.transitions:
                            raise ValueError("Observation-only state changed")
                item = dict(tape=tape.digest, family=spec.family, split=spec.split, arms=arms)
                groups[spec.split].append(item)
                pairs.write(json.dumps(item, sort_keys=True, separators=(",", ":"))+"\n")
                kind = arms["feedback"]["pair"]["kind"]
                category = "positive" if kind == "early" else "benign" if kind == "neither" else "adverse"
                if examples[category] is None:
                    examples[category] = dict(tape=tape.digest, kind=kind, traces={
                        k:trace(trials[k], diagnostic, fitted) for k in ("passive", "feedback")})
        stats = {k:summarize(g, enabled) for k,g in groups.items()}
        write(stage/"examples.json", examples)
        write(stage/"wall.json", wall)
        return dict(verdict=decision(stats, enabled), efficacy_test=enabled, groups=stats, diagnostic=diagnostic,
                    policy=authority.policy, examples={k:v["kind"] if v else None for k,v in examples.items()},
                    runs=len(records), protocol=fingerprint(inputs))
    with threadpool_limits(limits=1):
        return publish(out, inputs, build, "summary.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--eligibility", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.fit, args.eligibility, args.out)
    print(report["verdict"], report["runs"], report["examples"], verify(args.out))
