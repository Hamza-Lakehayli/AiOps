"""Workload-level inference for matched V7 / V7.5 comparisons."""

from collections import Counter

import numpy as np
from sklearn.metrics import average_precision_score

from lab7 import metrics,selection
from .fit import LAG,exposure,publications


def warnings(run,policy):
    emitted=publications(run,policy)
    counts,leads=selection.match(emitted,run["events"])
    opportunities=set()
    for row in run["rows"]:
        if row["features"] is None:
            continue
        t=row["tick"]+LAG
        onset=selection.next_event(t,run["events"])
        if isinstance(onset,int) and 300<=onset-t<=600:
            opportunities.add(onset)
    return dict(total=len(run["events"]),counts=counts,seconds=leads,exposure=exposure(run),
                opportunities=len(opportunities))


def summary(records,draws,minimum):
    data=metrics.aggregate(records,draws,minimum)
    if "opportunities" in records[0]:
        n=sum(r["opportunities"] for r in records)
        data["opportunities"]=n
        data["recall_observable"]=data["useful"]/n if n else None
    if "visibility" in records[0]:
        seconds=Counter()
        for row in records:
            seconds.update(row["visibility"])
        data["visibility_hours"]={k:seconds[k]/3600 for k in ("full","partial","unknown")}
    return data


def paired(records,profiles,minimum):
    draws=metrics.indices(profiles)
    base=[r["v7"] for r in records]
    trial=[r["v75"] for r in records]
    if any(a["total"]!=b["total"] for a,b in zip(base,trial,strict=True)):
        raise ValueError("Unpaired outcomes")
    gains=[b["counts"].get("useful",0)-a["counts"].get("useful",0) for a,b in zip(base,trial)]
    totals=[x["total"] for x in base]
    result=dict(v7=summary(base,draws,minimum),v75=summary(trial,draws,minimum),
                gain_95=metrics.interval(gains,totals,draws))
    breakdown={}
    for name in sorted(set(profiles)):
        indices=[i for i,p in enumerate(profiles) if p==name]
        stats={"runs":len(indices),"episodes":sum(totals[i] for i in indices)}
        for key,arm in (("v7",base),("v75",trial)):
            counts=Counter()
            for i in indices:
                counts.update(arm[i]["counts"])
            stats[key]=dict(useful=counts["useful"],emissions=counts.total(),censored=counts["censored"])
        breakdown[name]=stats
    result["profiles"]=breakdown
    return result


def calibration(rows,base_rate):
    if not rows:
        return {"n":0,"ap":None,"brier":None,"constant":None,"ece":None}
    truth,p=np.asarray(rows).T
    ids=np.minimum((p*10).astype(int),9)
    return dict(n=len(rows),positive=int(truth.sum()),ap=float(average_precision_score(truth,p))
                if len(set(truth))>1 else None,brier=float(np.mean((truth-p)**2)),
                constant=float(np.mean((truth-base_rate)**2)),
                ece=float(sum(abs((p-truth)[ids==k].sum()) for k in range(10))/len(p)))


def verdict(results,selected):
    reasons=[]
    if selected["method"]=="never":
        reasons.append("no_selection")
    for split in ("test","shift"):
        for stress in (False,True):
            name=split+("_stress" if stress else "")
            item=results[name]
            if item["runs"]!=1600:
                reasons.append(name+":incomplete")
            if set(item["detection"])!={"checkout_errors","checkout_latency","fulfilment_delay"}:
                reasons.append(name+":incomplete_families")
            for family,pair in item["detection"].items():
                reasons.extend(f"{name}:{family}:{code}" for code in pair["v75"]["failures"])
            pair=item["forecast"]
            arm=pair["v75"]
            reasons.extend(f"{name}:forecast:{code}" for code in arm["failures"])
            bounds=pair["gain_95"]["bounds"]
            if not stress and (not bounds or bounds[0]<=0):
                reasons.append(name+":forecast:no_paired_gain")
            if stress and (not arm["useful"] or arm["useful"]<pair["v7"]["useful"]):
                reasons.append(name+":forecast:stress_regression")
    return dict(reasons=reasons,offline="hold" if reasons else "candidate_for_shadow_review",
                live_latency="not_measured",authority=False)
