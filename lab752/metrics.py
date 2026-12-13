"""Paired summary, common exposure and refusal gates for the shadow study."""

from collections import Counter

from lab7.metrics import indices,interval
from lab751 import metrics as original
from ops7.rules import FAMILIES
from . import mitigation,scoring

ARMS=("v751","v752")


def services(rows,arm):
    result={}
    for name,families in (("gateway",FAMILIES[:2]),("fulfilment",FAMILIES[2:])):
        exposure=sum(r["coverage"].get(name,0) for r in rows)
        counts=Counter()
        for row in rows:
            for family in families:
                counts.update(row["detection"][family][arm]["counts"])
        burden=counts.total()-counts["useful"]
        result[name]=dict(days=exposure/86400,non_useful=burden,
                          burden=burden*86400/exposure if exposure else None)
    return result


def group(rows,stress):
    if (len(rows)!=1600 or len({r["key"] for r in rows})!=1600 or any(r["stress"]!=stress for r in rows)
            or sorted(Counter(r["profile"] for r in rows).values())!=[160]*10):
        raise ValueError("Incomplete regime")
    profiles=[r["profile"] for r in rows]
    draws=indices(profiles)
    result=dict(runs=len(rows),detection={},forecasts={},profiles={},
                services={arm:services(rows,arm) for arm in ARMS},
                mitigation=mitigation.aggregate([r["mitigation"] for r in rows],draws))
    for family in FAMILIES:
        pair={}
        for arm in ARMS:
            pair[arm]=[r["detection"][family][arm] for r in rows]
        if any(a["events"].get("initial",0)!=b["events"].get("initial",0) or a["exposure"]!=b["exposure"]
               for a,b in zip(*pair.values(),strict=True)):
            raise ValueError("Changed initial signal or exposure")
        measures={arm:original.stats(pair[arm],draws,.8 if stress else .9) for arm in ARMS}
        delta=original.paired(pair["v751"],pair["v752"],draws)
        reduction=[sum(a["counts"].values())-sum(b["counts"].values())
                   for a,b in zip(pair["v751"],pair["v752"],strict=True)]
        days=[r["exposure"]/86400 for r in pair["v752"]]
        result["detection"][family]=dict(**measures,gain_95=delta,
                                        fewer_pages_per_day_95=interval(reduction,days,draws))
    for name in scoring.HORIZONS:
        records=[r["forecasts"][name] for r in rows]
        result["forecasts"][name]=dict(**original.stats(records,draws,.85),
                                      setup_possible=sum(r["setup_possible"] for r in records))
    combined=Counter()
    for row in rows:
        combined.update(row["forecasts"]["combined"])
    result["combined"]=dict(combined)
    for name in sorted(set(profiles)):
        subset=[r for r in rows if r["profile"]==name]
        summary=dict(runs=len(subset),forecasts={},detection={})
        for horizon in scoring.HORIZONS:
            data=[r["forecasts"][horizon] for r in subset]
            summary["forecasts"][horizon]=dict(episodes=sum(r["total"] for r in data),
                hits=sum(r["counts"].get("useful",0) for r in data),
                emissions=sum(sum(r["counts"].values()) for r in data))
        for family in FAMILIES:
            summary["detection"][family]={}
            for arm in ARMS:
                counts=Counter()
                for r in subset:
                    counts.update(r["detection"][family][arm]["counts"])
                summary["detection"][family][arm]=dict(counts)
        result["profiles"][name]=summary
    return result


def decision(results):
    reasons=[]
    for name in ("mixed","mixed_stress","abrupt","abrupt_stress"):
        item=results.get(name)
        if not item or item["runs"]!=1600:
            reasons.append(name+":missing")
            continue
        for family in FAMILIES:
            reasons.extend(f"{name}:{family}:{k}" for k in item["detection"][family]["v752"]["failures"])
        for service,data in item["services"]["v752"].items():
            if data["burden"] is None or data["burden"]>=1:
                reasons.append(f"{name}:{service}:service_budget")
        for horizon in scoring.HORIZONS:
            reasons.extend(f"{name}:{horizon}:{k}" for k in item["forecasts"][horizon]["failures"])
        counterfactual=item["mitigation"]
        comparison=counterfactual["comparisons"]["passive"]
        if not comparison["supported"] or comparison["reduction"]<.3:
            reasons.append(name+":mitigation_target")
        if counterfactual["arms"]["prepared"]["induced"]:
            reasons.append(name+":induced")
    return dict(offline="hold" if reasons else "shadow_review_only",reasons=reasons,authority=False)
