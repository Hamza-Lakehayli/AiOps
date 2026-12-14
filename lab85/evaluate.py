"""Paired cold, behavioural and feedback evaluation. No test labels enter observation."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from ops84.extract import fingerprint
from ops85.store import PENDING
from .workloads import APPS, FIRST, Trial

ROOT = Path(__file__).resolve().parents[1]
REPEATS = 20


def sequence(trial):
    """Training precedes all scored incidents. Freeze the model for the comparison."""
    for i in range(8):
        trial.healthy(100+2*i)
    for i in range(8):
        trial.healthy(180+i, 60)
    for i in range(3):
        trial.confirm(i)
    trial.now += 120
    revision = trial.engine.journal.inspect()["revision"]
    if revision != 19:
        raise ValueError("Unexpected fit")
    # Same observed signature with different underlying explanations in two holdouts.
    tests = [
        ("identifiers", 106, {}, None),
        ("traffic", 182, dict(count=60), None),
        ("drift", 124, {}, None),
        ("drift", 139, {}, None),
        ("drift", 155, {}, None),
        ("benign_novelty", 116, dict(pattern="cache"), None),
        ("sparse", 100, dict(count=5), None),
        ("delayed", 100, dict(delay=True), None),
        ("maintenance", 100, dict(exclusion="maintenance"), None),
        ("deployment", 100, dict(exclusion="deployment"), None),
        ("synthetic", 100, dict(exclusion="synthetic"), None),
        ("gap", 100, dict(exclusion="gap"), None),
        ("subthreshold", 430, {}, "dependency_latency"),
        ("lookalike", 430, {}, "network_delay"),
        ("template", 110, dict(pattern="retry"), "network_delay"),
        ("transition", 110, dict(pattern="reverse"), "deployment_regression"),
        ("documented", 1780, {}, "dependency_latency"),
    ]
    rows = []
    for scenario, duration, options, cause in tests:
        item, delay = trial.window(duration, **options)
        if item["revision"] != revision:
            raise ValueError("Learning on the holdout")
        comparison = item["comparison"]
        valid = not set(item["window"]["exclusions"])-{"breach", "incident", "error"}
        if not valid and item["phase"] != "excluded":
            raise ValueError("Unexpected eligibility")
        rows.append(dict(scenario=scenario, target=cause, cold=delay,
                         adaptive=delay if delay is not None else 60 if comparison["advisory"] else None,
                         prediction=item["shadow"]["cause"], valid=valid, ready=comparison["ready"],
                         novelty=any(comparison["novelty"].values()), support=comparison["support"]))
        # No previous-incident evidence in the next service window.
        trial.now += 60
    trial.now = 86400+21600
    unseen, _ = trial.window(200)
    if unseen["comparison"]["ready"]:
        raise ValueError("Cross-season transfer")
    trial.now = 2*86400
    resumed, _ = trial.window(115)
    if resumed["comparison"]["support"] != 8:
        raise ValueError("Lost season")
    store = trial.engine.journal
    if trial.source in json.dumps(store.inspect(True)) or trial.source.encode() in store.path.read_bytes():
        raise ValueError("Retained private identifier")
    return rows


def contamination(home):
    trial = Trial(home, "dispatch", FIRST+1000)
    for season in range(2):
        trial.now = 86400+season*21600
        for i in range(8):
            trial.healthy(100+i)
    journal = trial.engine.journal
    def baseline():
        return fingerprint([w for w in journal.inspect(True)["windows"] if w["phase"] == "healthy"])
    before = baseline()
    trial.now = 2*86400
    excluded = 0
    for _ in range(480):
        fault, _ = trial.window(420)
        if fault["phase"] != "excluded" or not fault["comparison"]["advisory"]:
            raise ValueError("Prolonged fault became normal")
        try:
            journal.review(fault["ref"], "healthy")
        except ValueError:
            excluded += 1
        else:
            raise ValueError("Contamination allowed")
    after = baseline()
    data = journal.inspect()
    if before != after or excluded != 480 or data["counts"]["excluded"] > PENDING:
        raise ValueError("Reference or retention violation")
    return dict(minutes=480, refused_updates=excluded, unchanged=before == after,
                revision=data["revision"], retained=data["counts"], final_file_bytes=journal.path.stat().st_size)


def summarize(rows):
    valid = [r for r in rows if r["valid"]]
    incidents = [r for r in valid if r["target"]]
    controls = [r for r in valid if not r["target"]]
    result = dict(windows=len(rows), eligible=len(valid), coverage=len(valid)/len(rows),
                  eligible_control_days=len(controls)/1440,
                  supported=sum(r["ready"] for r in valid), positive=len(incidents), negative=len(controls))
    for arm in ("cold", "adaptive"):
        delays = [r[arm] for r in incidents if r[arm] is not None]
        false = sum(r[arm] is not None for r in controls)
        result[arm] = dict(hits=len(delays), recall=len(delays)/len(incidents), false_minutes=false,
                           false_per_eligible_control_day=false*1440/len(controls),
                           median_delay_s=median(delays) if delays else None)
    novelty = [r for r in valid if r["novelty"]]
    matched = sum(r["scenario"] in ("template", "transition") for r in novelty)
    proposed = [r for r in incidents if r["prediction"]]
    correct = sum(r["target"] == r["prediction"] for r in proposed)
    result["novelty"] = dict(detected=len(novelty), incident_related=matched,
                             incident_precision=matched/len(novelty) if novelty else None)
    result["feedback"] = dict(proposed=len(proposed), correct=correct, abstained=len(incidents)-len(proposed),
                              accuracy=correct/len(incidents), precision=correct/len(proposed) if proposed else None,
                              false_suggestions=sum(bool(r["prediction"]) for r in controls))
    result["by_scenario"] = {}
    for key in sorted({r["scenario"] for r in rows}):
        subset = [r for r in rows if r["scenario"] == key]
        result["by_scenario"][key] = dict(n=len(subset), eligible=sum(r["valid"] for r in subset),
                                         cold=sum(r["cold"] is not None for r in subset),
                                         adaptive=sum(r["adaptive"] is not None for r in subset),
                                         predictions=Counter(r["prediction"] or "abstain" for r in subset))
    return result


def run():
    results = {}
    for i,app in enumerate(APPS):
        rows = []
        for repeat in range(REPEATS):
            with TemporaryDirectory() as tmp:
                rows.extend(sequence(Trial(Path(tmp), app, FIRST+i*REPEATS+repeat)))
        results[app] = summarize(rows)
    with TemporaryDirectory() as tmp:
        prolonged = contamination(Path(tmp))
    files = [ROOT/"docs/plans/v85-continuous-learning.md"]
    for folder in ("ops85", "lab85", "ops84", "knowledge/cold-start"):
        files.extend(p for p in (ROOT/folder).glob("*") if p.is_file() and p.suffix in (".py",".md"))
    return dict(source="isolated_controlled_streams", seed=FIRST, repeats=REPEATS, results=results,
                contamination=prolonged, authority=False, decision="shadow_only",
                inputs={f.relative_to(ROOT).as_posix():sha256(f.read_bytes()).hexdigest() for f in sorted(files)})


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
