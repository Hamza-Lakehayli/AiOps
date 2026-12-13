"""Count every page, and credit at most one page per independent episode."""

from collections import Counter

from lab7.metrics import indices,interval
from lab7.workloads import END
from lab75.metrics import summary
from ops7.rules import FAMILIES


def match_pages(spans,pages,seconds,events):
    counts=Counter()
    credited=set()
    latencies=[]
    for published in pages:
        current=next((s for s in spans if s["onset"]<=published<=(s["recovered"] or END)),None)
        if current is None:
            recent=any(s["recovered"] is not None and 0<published-s["recovered"]<=120 for s in spans)
            counts["post_recovery" if recent else "unmatched"]+=1
        elif published<current["confirmed"]:
            counts["premature"]+=1
        elif current["onset"] in credited:
            counts["repeated"]+=1
        else:
            counts["useful"]+=1
            latencies.append(published-current["confirmed"])
            credited.add(current["onset"])
    return dict(total=len(spans),counts=counts,seconds=latencies,exposure=seconds,events=events)


def stats(rows,draws,minimum):
    result=summary(rows,draws,minimum)
    events=Counter()
    for row in rows:
        events.update(row.get("events",{}))
    result["events"]=dict(events)
    if (result["precision"] or 0)<.9 and "precision" not in result["failures"]:
        result["failures"].append("precision")
    return result


def paired(base,trial,draws):
    if len(base)!=len(trial) or any(a["total"]!=b["total"] for a,b in zip(base,trial)):
        raise ValueError("Mismatched support")
    gains=[b["counts"].get("useful",0)-a["counts"].get("useful",0) for a,b in zip(base,trial)]
    diff=interval(gains,[r["total"] for r in trial],draws)
    diff["extra_hits"]=sum(gains)
    diff["extra_emissions"]=sum(sum(r["counts"].values()) for r in trial)-sum(
        sum(r["counts"].values()) for r in base)
    return diff


def notification_cost(rows,arm):
    output={}
    for service,families in (("gateway",FAMILIES[:2]),("fulfilment",FAMILIES[2:])):
        exposure=sum(r["coverage"][arm].get(service,0) for r in rows)
        counts=Counter()
        for row in rows:
            for family in families:
                counts.update(row["detection"][family][arm]["counts"])
        output[service]=dict(days=exposure/86400,non_useful=counts.total()-counts["useful"],
                             burden=(counts.total()-counts["useful"])*86400/exposure if exposure else None)
    return output


def group(rows,stress):
    if len(rows)!=1600 or len({r["key"] for r in rows})!=1600 or any(r["stress"]!=stress for r in rows):
        raise ValueError("Incomplete or duplicate regime")
    profiles=[r["profile"] for r in rows]
    draws=indices(profiles)
    result={"runs":len(rows),"detection":{},"forecasts":{},"profiles":{},
            "services":{arm:notification_cost(rows,arm) for arm in ("v75","v751")}}
    for family in FAMILIES:
        base=[r["detection"][family]["v75"] for r in rows]
        trial=[r["detection"][family]["v751"] for r in rows]
        minimum=.80 if stress else .90
        result["detection"][family]=dict(v75=stats(base,draws,minimum),v751=stats(trial,draws,minimum),
                                         gain_95=paired(base,trial,draws))
    baseline=[r["forecasts"]["full"] for r in rows]
    for name in rows[0]["forecasts"]:
        sample=[r["forecasts"][name] for r in rows]
        result["forecasts"][name]=dict(**stats(sample,draws,.85),delta_vs_full=paired(baseline,sample,draws))
    for name in sorted(set(profiles)):
        subset=[r for r in rows if r["profile"]==name]
        per_profile={"runs":len(subset)}
        for family in FAMILIES:
            per_profile[family]={}
            arms=[[r["detection"][family][arm] for r in subset] for arm in ("v75","v751")]
            for arm,measurements in zip(("v75","v751"),arms):
                counts=Counter()
                for item in measurements:
                    counts.update(item["counts"])
                per_profile[family][arm]=dict(episodes=sum(m["total"] for m in measurements),counts=counts)
            per_profile[family]["gain_95"]=paired(*arms,indices([name]*len(subset)))
        per_profile["forecast"]={k:sum(r["forecasts"]["full"]["counts"].get(k,0) for r in subset)
                                 for k in ("useful","unmatched","late","ongoing","repeated")}
        per_profile["forecast"]["episodes"]=sum(r["forecasts"]["full"]["total"] for r in subset)
        result["profiles"][name]=per_profile
    return result


def decision(results):
    reasons=[]
    for regime in ("test","shift","challenge"):
        for suffix in ("","_stress"):
            name=regime+suffix
            if name not in results or results[name]["runs"]!=1600:
                reasons.append(name+":missing")
                continue
            r=results[name]
            for family in FAMILIES:
                reasons.extend(name+":"+family+":"+failure for failure in r["detection"][family]["v751"]["failures"])
            reasons.extend(name+":forecast:"+failure for failure in r["forecasts"]["full"]["failures"])
            for service,cost in r["services"]["v751"].items():
                if cost["burden"] is None or cost["burden"]>=1:
                    reasons.append(name+":"+service+":service_budget")
    return dict(offline="hold" if reasons else "candidate_for_shadow_review",reasons=reasons,authority=False)
