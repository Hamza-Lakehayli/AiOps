"""Blind-to-label investigation comparisons, separate provider and fallback accounting."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic

from lab7 import evidence
from ops7.profile import ROOT, load_profile
from ops7.windows import percentile
from ops8.investigate import JOURNEY, SCOPE
from ops82 import investigate, probes
from . import scenarios

REFERENCE = ROOT/"docs/evidence/v754-stable01.json"


def study(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}", name):
        raise ValueError("Invalid study name")
    return ROOT/"artifacts/v82"/name


def inputs():
    return dict(code=evidence.code("ops82.probes", "ops82.rank", "ops82.assistant", "ops82.investigate",
                                   "lab82.scenarios", "lab82.evaluate", "ops8.investigate", "ops8.advisor",
                                   "ops8.nvidia", "ops7.windows", "ops81.retrieve", "ops81.memory",
                                   "ops811.library", "ops812.graph", "ops812.context"),
                plan=evidence.digest(ROOT/"docs/plans/v82-investigation.md"),
                library=evidence.inventory(ROOT/"knowledge/shop"), first=scenarios.FIRST,
                stable01=evidence.digest(REFERENCE),
                replicates=scenarios.REPEATS, authority=False)


def manifest():
    records = []
    for repeat in range(scenarios.REPEATS):
        for treatment, target in scenarios.TARGETS.items():
            records.append(dict(seed=scenarios.FIRST+len(records), treatment=treatment, target=target,
                                provider_sample=repeat == 0))
    return records


def freeze(root):
    def build(_):
        records = manifest()
        if len({r["seed"] for r in records}) != 240:
            raise ValueError("Invalid protocol")
        return dict(records=records, provider_cases=sum(r["provider_sample"] for r in records))
    return evidence.publish(root/"protocol", inputs(), build)


def summarize(records, field):
    """None is a provider failure. [] is an explicit abstention."""
    counts = Counter()
    for row in records:
        proposed = row[field]
        target = row["target"]
        counts["answered"] += bool(proposed)
        counts["unavailable"] += proposed is None
        if target is not None:
            counts["attributable"] += 1
            counts["top1"] += bool(proposed and proposed[0] == target)
            counts["top3"] += bool(proposed and target in proposed[:3])
        else:
            counts["controls"] += 1
            counts["abstained"] += proposed == []
            counts["false_diagnosis"] += bool(proposed)
    return dict(counts=counts, cases=len(records), coverage=counts["answered"]/len(records),
                top1=counts["top1"]/counts["attributable"] if counts["attributable"] else None,
                top3=counts["top3"]/counts["attributable"] if counts["attributable"] else None)


def measure(records, home, provider):
    rows = []
    for record in records:
        started = monotonic()
        case, data = scenarios.sample(record["treatment"], record["seed"], home)
        collected = monotonic()-started
        local = investigate.diagnose(case, data, "off")
        row = dict(**record, deterministic=local["ranking"], seconds_local=monotonic()-started,
                   citations_verified=investigate.verify(local))
        if record["provider_sample"] and provider != "off":
            start = monotonic()
            assisted = investigate.diagnose(case, data, provider)
            if assisted["deterministic"] != row["deterministic"]:
                raise ValueError("Unpaired observations")
            row.update(model=assisted["advisor"]["ranking"], final=assisted["ranking"],
                       status=assisted["advisor"]["status"], seconds_model=collected+monotonic()-start,
                       assisted_references=investigate.verify(assisted))
        rows.append(row)
    return rows


def aggregate(rows, provider):
    if [{k:r[k] for k in ("seed", "treatment", "target", "provider_sample")} for r in rows] != manifest():
        raise ValueError("Reordered or incomplete cohort")
    report = dict(deterministic=summarize(rows, "deterministic"),
                  local_p95_s=percentile([r["seconds_local"] for r in rows]),
                  verified_records=sum(r["citations_verified"] > 0 for r in rows),
                  checked_references=sum(r["citations_verified"] for r in rows),
                  scenarios={key:summarize([r for r in rows if r["treatment"] == key], "deterministic")
                             for key in scenarios.TARGETS})
    if provider != "off":
        subset = [r for r in rows if r["provider_sample"]]
        if len(subset) != 12:
            raise ValueError("Unmatched model sample")
        for r in subset:
            if ((r["model"] is None) != (r["status"] != "validated")
                    or r["final"] != (r["model"] if r["model"] is not None else r["deterministic"])
                    or not set(r["final"]) <= set(r["deterministic"])):
                raise ValueError("Invalid provider or fallback credit")
        report["comparison"] = dict(provider=provider, status=Counter(r["status"] for r in subset),
                                    checked_references=sum(r["assisted_references"] for r in subset),
                                    model_p95_s=percentile([r["seconds_model"] for r in subset]),
                                    baseline=summarize(subset, "deterministic"), model=summarize(subset, "model"),
                                    with_fallback=summarize(subset, "final"))
    return report


def evaluate(root, provider):
    protocol = evidence.verify(root/"protocol", inputs())
    records = evidence.read(root/"protocol/report.json")["records"]
    if records != manifest():
        raise ValueError("Changed benchmark")
    def build(stage):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            scenarios.prepare(home)
            rows = measure(records, home, provider)
        evidence.write(stage/"paired.json", rows)
        return aggregate(rows, provider)
    folder = root/provider
    report = evidence.publish(folder, dict(protocol=protocol, provider=provider), build)
    if aggregate(evidence.read(folder/"paired.json"), provider) != report:
        raise ValueError("Unreconciled evaluation")
    return dict(**report, seal=evidence.verify(folder), authority=False)


def archive(path, provider):
    """Use the recorded platform projection only. The disturbance schedule is an external reference."""
    witness = evidence.read(REFERENCE)["live"]
    schedule = ((240, 420, "gateway"), (720, 900, "payments"), (1200, 1380, "fulfilment"))
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        ids = db.execute("""SELECT id FROM incidents WHERE scope=? AND journey=?
                            ORDER BY opened LIMIT 4""", (SCOPE, JOURNEY)).fetchall()
    if len(ids) != 3:
        raise ValueError("Expected the three-incident shop trial")
    records = []
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        scenarios.prepare(home)
        for uid, in ids:
            start = monotonic()
            case, data = probes.collect_case(path, uid, home, "current", "lexical")
            result = investigate.diagnose(case, data, provider)
            episode, = [e for e in witness["episodes"] if e["family"] == case["family"]]
            if abs(episode["confirmed"]-case["cutoff"]) > 5:
                raise ValueError("Expected the stable01 shop profile")
            offset = episode["onset"]-witness["start"]
            expected, = [service for a,b,service in schedule if a <= offset < b]
            records.append(dict(family=case["family"], location=result["location"],
                                expected=expected, immediate=result["immediate"],
                                underlying=result["underlying_trigger"], reason=result["reason"],
                                provider_status=result["advisor"]["status"], elapsed_s=round(monotonic()-start, 3),
                                cited_document=bool(result.get("passage")), tools=result["tools"]))
    if {r["family"] for r in records} != {s["family"] for s in witness["episodes"]}:
        raise ValueError("Unexpected trial family")
    return dict(provider=provider, cases=records, source="retrospective_lab", authority=False)


def release(root, provider):
    measured = evaluate(root, provider)
    folder = root/("archive_"+provider)
    seal = evidence.verify(folder, dict(protocol=evidence.verify(root/"protocol"), provider=provider))
    timed = evidence.read(folder/"report.json")
    reasons = ["small_retrospective_sample", "no_independent_field_labels", "claim_accuracy_unqualified"]
    if measured["verified_records"] != 240:
        reasons.append("citations")
    for name, metrics in (("deterministic", measured["deterministic"]),
                          ("model", measured.get("comparison", {}).get("model"))):
        if not metrics or metrics["top1"] < .85 or metrics["top3"] < .95:
            reasons.append(name+":accuracy")
        if metrics and metrics["counts"]["abstained"] != metrics["counts"]["controls"]:
            reasons.append(name+":control_abstention")
    if measured.get("comparison", {}).get("model_p95_s", 30) >= 30 or any(
            r["elapsed_s"] >= 30 for r in timed["cases"]):
        reasons.append("latency")
    if any(r["location"] != r["expected"] for r in timed["cases"]):
        reasons.append("archive_location")
    result = dict(synthetic=measured, retrospective=timed, decision="advisory_only", reasons=reasons,
                  protocol=evidence.verify(root/"protocol"), archive=seal, authority=False)
    return evidence.publish(root/("release_"+provider), dict(benchmark=measured["seal"], archive=seal), lambda _:result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze", "run", "archive", "verify"])
    parser.add_argument("--study", required=True)
    parser.add_argument("--advisor", choices=["nvidia", "local", "off"], default="nvidia")
    args = parser.parse_args()
    root, provider = study(args.study), args.advisor
    if args.command == "freeze":
        print(len(freeze(root)["records"]), evidence.verify(root/"protocol"))
    elif args.command == "run":
        report = evaluate(root, provider)
        print(report["deterministic"], report.get("comparison"), report["seal"])
    elif args.command == "archive":
        config = dict(protocol=evidence.verify(root/"protocol", inputs()), provider=provider)
        print(evidence.publish(root/("archive_"+provider), config,
              lambda _:archive(load_profile().home/"platform.sqlite", provider)))
    else:
        print(release(root, provider)["reasons"], evidence.verify(root/("release_"+provider)))
