"""Reconcile matched evidence against the locked inventory before publication."""

import argparse
from collections import Counter
import json
from math import isclose

from lab7 import evidence
from ops7.rules import FAMILIES
from . import ablation,evaluate,live,metrics,protocol


def check_rows(rows,summary):
    counts=Counter()
    for row in rows:
        counts.update(row["counts"])
        if len(row["seconds"])!=row["counts"].get("useful",0) or len(row["seconds"])>row["total"]:
            raise ValueError("Credit count disagrees with timestamps")
        if "opportunities" in row and not (len(row["seconds"])<=row["opportunities"]<=row["total"]
                                            and all(300<=lead<=600 for lead in row["seconds"])):
            raise ValueError("Invalid forecast lead or exposure")
    n=counts.total()-counts["censored"]
    total=sum(row["total"] for row in rows)
    exposure=sum(row["exposure"] for row in rows)
    if (summary["episodes"]!=total or summary["emissions"]!=counts.total()
            or summary["useful"]!=counts["useful"] or dict(counts)!=summary["counts"]
            or not isclose(summary["days"]*86400,exposure)
            or summary["missed"]!=total-counts["useful"]):
        raise ValueError("Aggregate and matched counts disagree")
    for key,num,den in (("recall",counts["useful"],total),("precision",counts["useful"],n),
                        ("burden",(n-counts["useful"])*86400,exposure)):
        if den and (summary[key] is None or not isclose(summary[key],num/den)):
            raise ValueError(f"Incorrect {key}")
        if not den and summary[key] is not None:
            raise ValueError(f"{key} must be undefined without support")


def verify_offline(root):
    seal=evidence.verify(root/"evaluation",evaluate.inputs(root))
    report=evidence.read(root/"evaluation/report.json")
    manifest=evidence.read(root/"protocol/report.json")["records"]
    if manifest!=list(protocol.records()) or report["decision"]!=metrics.decision(report["results"]):
        raise ValueError("Cohort or decision mismatch")
    groups=0
    with (root/"evaluation/paired.jsonl").open(encoding="utf-8") as stream:
        for split in protocol.REGIMES:
            expected=[item for item in manifest if item["recipe"]["split"]==split]
            clean,impaired=[],[]
            for item in expected:
                pair=[json.loads(next(stream)) for _ in range(2)]
                evaluate.check_batch([item],pair)
                for row,target in zip(pair,(clean,impaired),strict=True):
                    if row["profile"]!=item["recipe"]["profile"]:
                        raise ValueError("Wrong profile")
                    if set(row["forecasts"])!={"full","raw_margin",*ablation.REMOVALS}:
                        raise ValueError("Incomplete ablation")
                    if row["forecasts"]["full"]!=row["forecasts"]["raw_margin"]:
                        raise ValueError("Equivalent margin changed decisions")
                    for family in FAMILIES:
                        stats=row["detection"][family]
                        new=stats["v751"]
                        if (stats["v75"]["total"]!=new["total"]
                                or new["total"]!=pair[0]["detection"][family]["v751"]["total"]
                                or sum(new["counts"].values())!=sum(new["events"].get(k,0)
                                                                   for k in ("initial","escalation"))):
                            raise ValueError("Broken episode or notification pairing")
                    target.append(row)
            for suffix,rows in (("",clean),("_stress",impaired)):
                result=report["results"][split+suffix]
                if not len(rows)==result["runs"]==1600:
                    raise ValueError("Incomplete test coverage")
                for family in FAMILIES:
                    for arm in ("v75","v751"):
                        check_rows([r["detection"][family][arm] for r in rows],result["detection"][family][arm])
                for name,summary in result["forecasts"].items():
                    check_rows([r["forecasts"][name] for r in rows],summary)
                for arm in ("v75","v751"):
                    if metrics.notification_cost(rows,arm)!=result["services"][arm]:
                        raise ValueError("Duplicate service exposure")
                groups+=1
        if stream.read().strip():
            raise ValueError("Unexpected extra results")
    return dict(seal=seal,matched_rows=groups*1600,independent_workloads=len(manifest),**report)


def verify_live(root):
    seal=evidence.verify(root/"live",live.inputs())
    report=evidence.read(root/"live/report.json")
    timeline=evidence.read(root/"live/timeline.json")
    if not timeline or len(timeline)!=report["ticks"] or len(timeline)!=live.DURATION//5:
        raise ValueError("Missing live observations")
    first=timeline[0]["tick"]
    for i,item in enumerate(timeline):
        if (item["authority"] or item["tick"]!=first+5*i or item["published"]<item["tick"]
                or any(d["authority"] for d in item["indicators"].values())):
            raise ValueError("Invalid publication history")
    for family in FAMILIES:
        pages=[r["published"] for r in timeline if r["indicators"][family]["page"]]
        episodes=[e for e in report["episodes"] if e["family"]==family]
        matched=live.metrics.page_metrics(episodes,pages,live.DURATION)
        if any(report["families"][family][k]!=v for k,v in matched.items()):
            raise ValueError("Live page reconciliation failed")
    signals=[r["forecast"]["published"] for r in timeline if r["forecast"] and r["forecast"]["warning"]]
    counts,leads=live.selection.match(signals,[e for e in report["episodes"] if e["family"]=="fulfilment_delay"],
                                      timeline[-1]["tick"])
    if dict(counts)!=report["forecast"]["counts"] or leads!=report["forecast"]["lead_s"]:
        raise ValueError("Live forecast reconciliation failed")
    return dict(seal=seal,**report)


def release(offline,timed):
    reasons=list(offline["decision"]["reasons"])
    if not timed["integrity"] or timed["starts"] or timed["missing"] or timed["unexpected"]:
        reasons.append("live:integrity")
    for family in FAMILIES:
        info=timed["families"][family]
        if info["total"]<50 or info["exposure"]<30*86400:
            reasons.append("live:"+family+":support")
        if info["p95_s"] is None or info["p95_s"]>=5:
            reasons.append("live:"+family+":latency")
    return dict(decision="hold" if reasons else "review_only",authority=False,reasons=reasons)


def publish(root):
    offline=verify_offline(root)
    timed=verify_live(root)
    inputs=dict(evaluation=offline["seal"],live=timed["seal"],code=evidence.code("lab751.report"))
    return evidence.publish(root/"release",inputs,lambda _:dict(offline=offline,live=timed,
                            conclusion=release(offline,timed)))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["verify","offline","live"])
    parser.add_argument("--study",required=True)
    args=parser.parse_args()
    root=live.study(args.study)
    if args.command=="verify":
        print(publish(root)["conclusion"],evidence.verify(root/"release"))
    elif args.command=="offline":
        print(verify_offline(root)["decision"])
    else:
        print(verify_live(root))
