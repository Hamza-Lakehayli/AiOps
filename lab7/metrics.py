"""Run-level matching, cluster resampling, and scored-window diagnostics."""

from collections import Counter

import numpy as np
from sklearn.metrics import average_precision_score

from ops7.models import METHODS
from .selection import measure, summarize
from .workloads import END, WARMUP


def indices(profiles):
    rng = np.random.default_rng(42)
    families = np.asarray(profiles)
    blocks = []
    for name in sorted(set(profiles)):
        group = np.flatnonzero(families==name)
        blocks.append(group[rng.integers(len(group),size=(1000,len(group)))])
    return np.concatenate(blocks,axis=1)


def interval(numerator,denominator,draws):
    num = np.asarray(numerator)[draws].sum(axis=1)
    den = np.asarray(denominator)[draws].sum(axis=1)
    valid = den>0
    return dict(excluded=int((~valid).sum()),draws=len(draws),
                bounds=np.percentile(num[valid]/den[valid],[2.5,97.5]).tolist() if valid.any() else None)


def gate(result, minimum):
    return [reason for reason,ok in (
        ("support",result["positive_runs"]>=50),("exposure",result["days"]>=30),
        ("precision",(result["precision"] or 0)>=.85),("recall",(result["recall"] or 0)>=minimum),
        ("burden",result["burden"] is not None and result["burden"]<1)) if not ok]


def aggregate(records,draws,minimum):
    counts = Counter()
    for record in records:
        counts.update(record["counts"])
    totals = [r["total"] for r in records]
    hits = [r["counts"].get("useful",0) for r in records]
    emissions = [sum(r["counts"].values())-r["counts"].get("censored",0) for r in records]
    seconds = [r["exposure"] for r in records]
    leads = [s for r in records for s in r["seconds"]]
    result = summarize(counts,sum(totals),sum(seconds)/86400)
    result.update(runs=len(records),positive_runs=sum(n>0 for n in totals),missed=sum(totals)-sum(hits),
                  recall_95=interval(hits,totals,draws),precision_95=interval(hits,emissions,draws),
                  burden_95=interval([(e-h)*86400 for e,h in zip(emissions,hits)],seconds,draws),
                  coverage=sum(seconds)/len(records)/(END-WARMUP),
                  p50_p95_seconds=np.percentile(leads,[50,95]).tolist() if leads else None)
    result["failures"] = gate(result,minimum)
    return result


def page_metrics(spans,pages,exposure):
    credited = set()
    delays = []
    counts = Counter()
    for t in pages:
        index = next((i for i,e in enumerate(spans) if e["confirmed"]<=t and
                      (e["recovered"] is None or t<=e["recovered"])),None)
        if index is None:
            counts["unmatched"] += 1
        elif index in credited:
            counts["repeated"] += 1
        else:
            counts["useful"] += 1
            credited.add(index)
            delays.append(t-spans[index]["confirmed"])
    return dict(total=len(spans),counts=counts,seconds=delays,exposure=exposure)


def forecasts(group,policy,draws):
    records = []
    for run in group:
        counts,leads = measure(run,policy)
        records.append(dict(total=len(run["events"]),counts=counts,seconds=leads,
                            exposure=sum(60 for r in run["rows"] if r["features"] and r["tick"]<END)))
    stats = aggregate(records,draws,.5)
    stats["policy"] = policy
    return stats,[r["counts"]["useful"] for r in records]


def quality(group,base_rate):
    results = {}
    for name in METHODS:
        rows = [r for run in group for r in run["rows"] if r["label"] is not None and r["scores"][name] is not None]
        y = np.array([r["label"] for r in rows])
        raw = [r["scores"][name] for r in rows]
        output = dict(scored=len(y),positive=int(y.sum()),ap=None,brier=None,baseline_brier=None,ece=None)
        if len(np.unique(y))==2:
            output["ap"] = float(average_precision_score(y,raw))
        if rows and all(name in r["scores"]["probabilities"] for r in rows):
            p = np.array([r["scores"]["probabilities"][name] for r in rows])
            bins = np.minimum((p*10).astype(int),9)
            output.update(brier=float(np.mean((y-p)**2)),baseline_brier=float(np.mean((y-base_rate)**2)),
                          ece=float(sum(abs((p-y)[bins==k].sum()) for k in range(10))/len(y)))
        results[name] = output
    return results
