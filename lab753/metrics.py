"""Denominators and paired estimates for the locked V7.5.3 study."""

from collections import Counter

from lab7.metrics import indices
from lab751.metrics import paired, stats
from lab752.scoring import HORIZONS
from ops7.rules import FAMILIES
from . import evaluate, protocol, recovery


def totals(items):
    counts = Counter()
    for item in items:
        counts.update(item)
    return dict(counts)


def services(items):
    result = {}
    for name, families in (("gateway", FAMILIES[:2]), ("fulfilment", FAMILIES[2:])):
        counted = Counter()
        exposure = sum(item["coverage"].get(name, 0) for item in items)
        for item in items:
            for family in families:
                counted.update(item["detection"][family]["counts"])
        burden = counted.total()-counted["useful"]
        result[name] = dict(days=exposure/86400, non_useful=burden,
                            burden=burden*86400/exposure if exposure else None)
    return result


def gains(rows, family):
    saved = lost = 0
    for row in rows:
        for span in row["episodes"]:
            if span["family"] != family:
                continue
            old, new = [any(span["confirmed"] <= t <= (span["recovered"] or evaluate.END)
                            for t in row[arm]["pages"][family]) for arm in evaluate.ARMS]
            saved += new and not old
            lost += old and not new
    return dict(recovered_hits=saved, lost_hits=lost)


def compact(items):
    return dict(episodes=sum(t["total"] for t in items), counts=totals(t["counts"] for t in items))


def breakdown(rows):
    result = {}
    for name in protocol.PROFILES:
        group = [r for r in rows if r["profile"] == name]
        profile = dict(runs=len(group))
        for arm in evaluate.ARMS:
            profile[arm] = {k: compact([r[arm]["detection"][k] for r in group]) for k in FAMILIES}
            profile[arm].update({k: compact([r[arm]["forecasts"][k] for r in group]) for k in HORIZONS})
        profile["empirical"] = compact([r["v753"]["empirical"] for r in group])
        profile["service"] = {
            arm: {k:sum(r["recovery"]["arms"][arm][k] for r in group)
                  for k in ("late_jobs", "cost_s", "completed", "starts")}
            for arm in recovery.ARMS}
        result[name] = profile
    return result


def group(rows, split, stress):
    profiles = [r["profile"] for r in rows]
    if (Counter(profiles) != dict.fromkeys(protocol.PROFILES, protocol.REPEATS)
            or len({r["key"] for r in rows}) != len(rows)
            or any(r["split"] != split or r["stress"] != stress for r in rows)):
        raise ValueError("Incomplete regime")
    draws = indices(profiles)
    result = dict(runs=len(rows), detection={}, forecasts={}, services={}, sources_s={}, confidence_s={},
                  combined={}, profiles=breakdown(rows), loss=totals(r["loss"] for r in rows),
                  recovery=recovery.summarize([r["recovery"] for r in rows], draws))
    for arm in evaluate.ARMS:
        items = [r[arm] for r in rows]
        result["services"][arm] = services(items)
        result["sources_s"][arm] = totals(t["sources"] for t in items)
        result["confidence_s"][arm] = totals(t["quality"] for t in items)
        result["combined"][arm] = totals(t["forecasts"]["combined"] for t in items)
    for key, names, minimum in (("detection", FAMILIES, .80 if stress else .90), ("forecasts", HORIZONS, .85)):
        for name in names:
            arms = {arm: [r[arm][key][name] for r in rows] for arm in evaluate.ARMS}
            item = {arm: stats(items, draws, minimum) for arm, items in arms.items()}
            item["delta_95"] = paired(arms["v752"], arms["v753"], draws)
            if key == "detection":
                item.update(gains(rows, name))
                if item["recovered_hits"]-item["lost_hits"] != item["delta_95"]["extra_hits"]:
                    raise ValueError("Inconsistent change in useful pages")
            else:
                for arm, items in arms.items():
                    item[arm]["setup_possible"] = sum(t["setup_possible"] for t in items)
            result[key][name] = item
    empirical = [r["v753"]["empirical"] for r in rows]
    primary = [r["v753"]["forecasts"]["short"] for r in rows]
    result["empirical"] = dict(**stats(empirical, draws, .85), vs_queue_95=paired(primary, empirical, draws))
    return result


def failures(results):
    reasons = []
    for split in protocol.REGIMES:
        for suffix in ("", "_stress"):
            name = split+suffix
            data = results.get(name)
            if not data or data["runs"] != 1200:
                reasons.append(name+":missing")
                continue
            for family in (*FAMILIES, *HORIZONS):
                measures = data["detection" if family in FAMILIES else "forecasts"][family]["v753"]
                reasons.extend(f"{name}:{family}:{k}" for k in measures["failures"])
            for service, summary in data["services"]["v753"].items():
                if summary["days"] < 30 or summary["burden"] is None or summary["burden"] >= 1:
                    reasons.append(f"{name}:{service}:budget")
            effect = data["recovery"]
            contrasts = effect["adaptive_vs"]
            active = effect["arms"]["adaptive"]
            if (effect["status"].get("paired", 0) < 50 or (contrasts["passive"]["reduction"] or 0) < .30
                    or (contrasts["prepared"]["reduction"] or 0) <= 0):
                reasons.append(name+":recovery_target")
            if (active["induced"] or active["completed"] != effect["offered"]
                    or active["late_jobs"] > effect["arms"]["prepared"]["late_jobs"]):
                reasons.append(name+":customer_harm")
    return reasons
