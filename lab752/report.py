"""Read-only reconciliation and release gates for the V7.5.2 shadow study."""

import argparse
from collections import Counter
import json
from math import isclose

from lab7 import evidence
from lab7.metrics import page_metrics
from lab751.report import check_rows
from ops7.rules import FAMILIES
from ops7.windows import percentile
from ops752.forecast import SHORT,band
from . import evaluate,live,metrics,mitigation,protocol,scoring


def verify_forecast(records,summary,name):
    """Use independent lead tests, then reconcile counts and exposure like previous studies."""
    for row in records:
        allowed=SHORT if name=="short" else (name,)
        if (any(band(lead) not in allowed for lead in row["seconds"])
                or row["setup_possible"]!=sum(lead>30 for lead in row["seconds"])
                or not len(row["seconds"])<=row["opportunities"]<=row["total"]):
            raise ValueError("Invalid warning band or opportunity")
    # The predecessor's generic verifier enforces 300–600 s when it sees
    # 'opportunities'. This study verifies its four separate windows above.
    counts=[{k:v for k,v in r.items() if k!="opportunities"} for r in records]
    check_rows(counts,summary)
    if (sum(r["opportunities"] for r in records)!=summary["opportunities"]
            or sum(r["setup_possible"] for r in records)!=summary["setup_possible"]):
        raise ValueError("Incorrect forecast denominator")


def verify_arms(rows,summary):
    if Counter(r["status"] for r in rows)!=summary["status"]:
        raise ValueError("Mismatched mitigation support")
    for arm in mitigation.ARMS:
        values=[r["arms"][arm] for r in rows]
        for key in ("completed","starts","cost_s","unavailable","induced","late_jobs"):
            if sum(v[key] for v in values)!=summary["arms"][arm][key]:
                raise ValueError("Inconsistent service costs")
        for record,work in zip(rows,values,strict=True):
            if (work["starts"] not in (0,1) or not 0<=work["cost_s"]<=mitigation.LEASE*work["starts"]
                    or work["completed"]>record["offered"] or (arm=="passive" and work["starts"])):
                raise ValueError("Invalid capacity or job count")
            if (work["recovery_s"] is not None)!=(record["status"]=="paired"):
                raise ValueError("Unsupported recovery credit")
        recovery=[v["recovery_s"] for v in values if v["recovery_s"] is not None]
        if recovery:
            if not all(0<=s<=mitigation.CAP for s in recovery) or not isclose(
                    sum(recovery)/len(recovery),summary["arms"][arm]["restricted_recovery_s"]):
                raise ValueError("Unreconciled recovery duration")


def check_pair(clean,stress):
    for family in FAMILIES:
        total=clean["detection"][family]["v751"]["total"]
        for row in (clean,stress):
            pair=row["detection"][family]
            for arm in metrics.ARMS:
                info=pair[arm]
                events=info["events"]
                if (info["total"]!=total or info["exposure"]!=pair["v751"]["exposure"]
                        or events.get("initial",0)!=pair["v751"]["events"].get("initial",0)
                        or sum(info["counts"].values())!=events.get("initial",0)+events.get("escalation",0)):
                    raise ValueError("Changed initial page, evidence or episode")
    for row in (clean,stress):
        forecasts=row["forecasts"]
        total=row["detection"]["fulfilment_delay"]["v751"]["total"]
        if any(forecasts[name]["total"]!=total for name in scoring.HORIZONS):
            raise ValueError("Missing forecast target")
        union=forecasts["combined"]
        if (union["any_operator_warning"]>total or
                union["any_operator_warning"]!=union["short_only"]+forecasts["early"]["counts"].get("useful",0)
                or union["early_and_short"]+union["short_only"]!=forecasts["short"]["counts"].get("useful",0)
                or sum(sum(forecasts[k]["counts"].values()) for k in SHORT)!=
                union["urgency_updates"]+sum(forecasts["short"]["counts"].values())):
            raise ValueError("Repeated urgency update or double credit")


def verify_offline(root):
    seal=evidence.verify(root/"evaluation",evaluate.inputs(root))
    report=evidence.read(root/"evaluation/report.json")
    manifest=evidence.read(root/"protocol/report.json")["records"]
    if (manifest!=list(protocol.records()) or report["decision"]!=metrics.decision(report["results"])
            or report["workloads"]!=3200 or report["stress_copies"]!=3200):
        raise ValueError("Invalid inventory or decision")
    with (root/"evaluation/paired.jsonl").open(encoding="utf-8") as stream:
        for regime in protocol.REGIMES:
            expected=[item for item in manifest if item["recipe"]["split"]==regime]
            groups=([],[])
            for item in expected:
                pair=[json.loads(next(stream)) for _ in groups]
                evaluate.check_batch([item],pair)
                check_pair(*pair)
                for group,row in zip(groups,pair,strict=True):
                    group.append(row)
            for suffix,rows in zip(("","_stress"),groups,strict=True):
                result=report["results"][regime+suffix]
                if len(rows)!=1600 or result["runs"]!=len(rows):
                    raise ValueError("Incomplete study")
                for arm in metrics.ARMS:
                    if metrics.services(rows,arm)!=result["services"][arm]:
                        raise ValueError("Service exposure mismatch")
                    for family in FAMILIES:
                        check_rows([r["detection"][family][arm] for r in rows],result["detection"][family][arm])
                for name in scoring.HORIZONS:
                    verify_forecast([r["forecasts"][name] for r in rows],result["forecasts"][name],name)
                verify_arms([r["mitigation"] for r in rows],result["mitigation"])
        if stream.read().strip():
            raise ValueError("Extra rows")
    return dict(seal=seal,**report)


def verify_live(root):
    seal=evidence.verify(root/"live",live.inputs(root))
    report=evidence.read(root/"live/report.json")
    timeline=evidence.read(root/"live/timeline.json")
    if len(timeline)!=live.DURATION//5 or report["ticks"]!=len(timeline) or report["authority"]:
        raise ValueError("Invalid real-time measurements")
    for i,item in enumerate(timeline,1):
        if (report["start"]+i*5!=item["tick"] or item["published"]<item["tick"]
                or item["authority"] or item["short"]["authority"]):
            raise ValueError("Incorrect clock or authorization")
        for d in item["indicators"].values():
            if d["authority"] or (d["event"]=="initial")!=(d["baseline_event"]=="initial"):
                raise ValueError("Incorrect operator event")
    for family in FAMILIES:
        spans=[e for e in report["episodes"] if e["family"]==family]
        for arm,field in (("v751","baseline_page"),("v752","page")):
            measured=report["families"][family][arm]
            pages=[item["published"] for item in timeline if item["indicators"][family][field]]
            matched=page_metrics(spans,pages,live.DURATION)
            if (any(measured[k]!=v for k,v in matched.items()) or len(pages)!=measured["emitted"]
                    or percentile(matched["seconds"])!=measured["p95_s"]):
                raise ValueError("Unreconciled live signal")
    delays=[s for s in report["episodes"] if s["family"]=="fulfilment_delay"]
    warnings=scoring.live_forecasts(timeline,delays,report["end"])
    forecasts=[r["early"] for r in timeline if r["early"] and r["early"]["value"] is not None]
    # Keep publication metadata, never raw business events or order references.
    alerts=[dict(time_s=round(item["short"]["published"]-report["start"],3),event=item["short"]["event"],
                 band=item["short"]["band"],eta_s=round(item["short"]["forecast"]["eta_s"],2))
            for item in timeline if item["short"]["event"]]
    return dict(seal=seal,forecasts=warnings,short_signals=alerts,early_scored=len(forecasts),
                early_outside_bands=sum(bool(f["drift"]) for f in forecasts),**report)


def release(offline,timed):
    reasons=list(offline["decision"]["reasons"])
    if (not timed["integrity"] or timed["starts"] or timed["missing"] or timed["unexpected"]
            or timed["matched"]!=2*timed["offered"] or timed["stale"]):
        reasons.append("live:integrity")
    for family in FAMILIES:
        data=timed["families"][family]["v752"]
        if data["total"]<50 or data["exposure"]<30*86400:
            reasons.append(f"live:{family}:support")
        if data["p95_s"] is None or data["p95_s"]>=5:
            reasons.append(f"live:{family}:latency")
        hits=data["counts"].get("useful",0)
        if not hits or hits<.9*data["total"] or hits<.9*data["emitted"]:
            reasons.append(f"live:{family}:quality")
    for name in scoring.HORIZONS:
        data=timed["forecasts"][name]
        hits=data["counts"].get("useful",0)
        if not hits or hits<.85*data["total"] or hits<.90*sum(data["counts"].values()):
            reasons.append(f"live:{name}:quality")
    return dict(decision="hold" if reasons else "review_only",reasons=reasons,authority=False)


def publish(root):
    offline=verify_offline(root)
    timed=verify_live(root)
    inputs=dict(evaluation=offline["seal"],live=timed["seal"],code=evidence.code("lab752.report"))
    return evidence.publish(root/"release",inputs,lambda _:dict(offline=offline,live=timed,
                            conclusion=release(offline,timed)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["verify","offline","live"])
    parser.add_argument("--study",required=True)
    args=parser.parse_args()
    root=protocol.study(args.study)
    if args.command=="verify":
        print(publish(root)["conclusion"],evidence.verify(root/"release"))
    elif args.command=="offline":
        print(verify_offline(root)["decision"])
    else:
        print(verify_live(root))
