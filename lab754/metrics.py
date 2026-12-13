"""Matched warning and customer-outcome comparisons, with locked qualification gates."""

from collections import Counter

from lab7.metrics import indices, interval
from lab751.metrics import paired, stats
from lab752.scoring import HORIZONS
from lab753.metrics import compact, services, totals
from ops7.rules import FAMILIES
from . import evaluate, protocol, recovery


def service(items, draws):
    arms = {arm:[r["arms"][arm] for r in items] for arm in recovery.ARMS}
    paired_count = sum(r["status"] == "paired" for r in items)
    result = dict(arms={}, contrasts={}, offered=sum(i["offered"] for i in items),
                  status=Counter(i["status"] for i in items), authority=False,
                  choices=Counter("%d+%d" % tuple(r["choice"]) for r in items if r["page"] is not None))
    elapsed = {}
    for name, records in arms.items():
        elapsed[name] = [r["recovery_s"] or 0 for r in records]
        summary = {k:sum(r[k] for r in records) for k in ("completed", "starts", "setup_s", "cost_s",
                                                         "unavailable", "late_jobs", "extra", "delay_s")}
        summary.update(release=Counter(r["reason"] for r in records),
                       mean_run_p95_s=sum(r["p95_s"] for r in records)/len(records),
                       recurrent_runs=sum(r["extra"] > 0 for r in records),
                       restricted_s=sum(elapsed[name])/paired_count if paired_count else None)
        result["arms"][name] = summary
    for name in recovery.ARMS:
        if name == "predictive":
            continue
        base = elapsed[name]
        gain = [a-b for a,b in zip(base, elapsed["predictive"], strict=True)]
        old, trial = arms[name], arms["predictive"]
        result["contrasts"][name] = dict(
            reduction=sum(gain)/sum(base) if sum(base) else None, reduction_95=interval(gain, base, draws),
            faster=sum(v > 0 for v in gain), slower=sum(v < 0 for v in gain),
            more_late=sum(a["late_jobs"] < b["late_jobs"] for a,b in zip(old, trial, strict=True)),
            extra_cost_s=sum(b["cost_s"]-a["cost_s"] for a,b in zip(old, trial, strict=True)))
    return result


def breakdown(rows):
    result = {}
    for name in protocol.PROFILES:
        group = [r for r in rows if r["profile"] == name]
        summary = dict(runs=len(group), service={})
        for arm in evaluate.ARMS:
            summary[arm] = {f:compact([r[arm]["detection"][f] for r in group]) for f in FAMILIES}
            summary[arm]["short"] = compact([r[arm]["forecasts"]["short"] for r in group])
        for arm in recovery.ARMS:
            values = [r["recovery"]["arms"][arm] for r in group]
            summary["service"][arm] = {k:sum(v[k] for v in values) for k in ("late_jobs", "extra", "cost_s")}
        result[name] = summary
    return result


def group(rows, split, stress):
    profiles = [r["profile"] for r in rows]
    if (Counter(profiles) != dict.fromkeys(protocol.PROFILES, 120)
            or len({r["key"] for r in rows}) != len(rows)
            or any(r["split"] != split or r["stress"] != stress for r in rows)):
        raise ValueError("Invalid regime coverage")
    draws = indices(profiles)
    results = dict(runs=len(rows), detection={}, forecasts={}, pages={}, combined={},
                   levels=totals(r["levels"] for r in rows), sources=totals(r["sources"] for r in rows),
                   profiles=breakdown(rows), service=service([r["recovery"] for r in rows], draws))
    for arm in evaluate.ARMS:
        items = [r[arm] for r in rows]
        results["pages"][arm] = services(items)
        results["combined"][arm] = totals(t["forecasts"]["combined"] for t in items)
    for key, names, minimum in (("detection", FAMILIES, .85 if stress else .90), ("forecasts", HORIZONS, .90)):
        for name in names:
            records = {arm:[r[arm][key][name] for r in rows] for arm in evaluate.ARMS}
            measures = {arm:stats(data, draws, minimum) for arm,data in records.items()}
            measures["delta_95"] = paired(records["v753"], records["v754"], draws)
            if key == "forecasts":
                for arm,data in records.items():
                    measures[arm]["setup_possible"] = sum(r["setup_possible"] for r in data)
                    if name == "short" and (measures[arm]["precision"] or 0) < .95:
                        if "precision" not in measures[arm]["failures"]:
                            measures[arm]["failures"].append("precision")
            else:
                changes = Counter()
                for r in rows:
                    for span in r["episodes"]:
                        if span["family"] == name:
                            old, new = [any(span["confirmed"] <= t <= (span["recovered"] or evaluate.END)
                                            for t in r[a]["pages"][name]) for a in evaluate.ARMS]
                            changes["saved"] += new and not old
                            changes["lost"] += old and not new
                if changes["saved"]-changes["lost"] != measures["delta_95"]["extra_hits"]:
                    raise ValueError("Mismatch in recovered episodes")
                measures.update(changes)
            results[key][name] = measures
    return results


def service_failures(data):
    failed = []
    if data["status"].get("paired", 0) < 50:
        failed.append("recovery_support")
    active = data["arms"]["predictive"]
    extended = data["arms"]["extended"]
    if (data["contrasts"]["passive"]["reduction"] or 0) < .30:
        failed.append("recovery_target")
    if active["extra"]:
        failed.append("recurrence")
    if (active["completed"] != data["offered"] or active["late_jobs"] > extended["late_jobs"]
            or active["restricted_s"] is None or extended["restricted_s"] is None
            or active["restricted_s"] > extended["restricted_s"]):
        failed.append("customer_outcome")
    return failed


def failures(results):
    reasons = []
    for split in protocol.REGIMES:
        for suffix in ("", "_stress"):
            name = split+suffix
            item = results.get(name)
            if not item or item["runs"] != 1200:
                reasons.append(name+":missing")
                continue
            for family in (*FAMILIES, "short"):
                measure = item["forecasts" if family == "short" else "detection"][family]["v754"]
                reasons.extend(f"{name}:{family}:{k}" for k in measure["failures"])
            for key, value in item["pages"]["v754"].items():
                if value["days"] < 30 or value["burden"] is None or value["burden"] >= 1:
                    reasons.append(f"{name}:{key}:budget")
            reasons.extend(name+":"+k for k in service_failures(item["service"]))
    return reasons
