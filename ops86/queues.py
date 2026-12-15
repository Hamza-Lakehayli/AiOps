"""Live FIFO policy. The original conjunction remains a mechanism, not a symptom."""

from math import isfinite

from ops84.policy import FIELDS
from ops9.policy import Pressure,project
from ops9.shadow import CAP,SETUP,Planner


LIMITS = {"oldest_age":"Âge de tête hors limite","queue_depth":"Profondeur de file hors limite"}


def queue_report(policy,event,report):
    """An age sample cannot borrow depth from an earlier request, or vice versa."""
    service = event["service"]
    fields = event["fields"]
    required = set(policy["required"].get(service,())) & {"queue_depth","oldest_age_s"}
    if not required.intersection(fields):
        return report
    rows = report["evidence"]
    direct = {r["metric"]:k for k,r in rows.items() if r["service"]==service and r["metric"] in LIMITS
              and r["last"]==event["at"] and fields.get(FIELDS[r["metric"]])==r["observed"]}
    missing = required-{FIELDS[metric] for metric in direct}
    if missing:
        stale = {k for k,r in rows.items() if r["service"]==service and FIELDS[r["metric"]] in missing}
        hypotheses = []
        for h in report["hypotheses"]:
            if h["service"]==service and h["cause"]=="backlog":
                h = dict(h,support=[k for k in h["support"] if k not in stale],
                         against=[k for k in h["against"] if k not in stale],
                         missing=sorted(set(h["missing"])|missing),status="incomplete")
            hypotheses.append(h)
        gaps = dict(report["missing"])
        gaps[service] = sorted(set(gaps.get(service,[]))|missing)
        report = dict(report,hypotheses=hypotheses,missing=gaps,
                      evidence={k:r for k,r in rows.items() if k not in stale})
        if report["possible_mechanism"]=="backlog" or report["status"]=="within_observed_limits":
            report.update(possible_mechanism=None,status="unknown")
    if event["code"] or report["possible_mechanism"]:
        return report
    for metric in LIMITS:
        if metric in direct and rows[direct[metric]]["breach"]:
            checks = [v for v in policy["instructions"] if v["node"]==service]
            citations = {**report["citations"],**{v["ref"]:policy["references"][v["ref"]] for v in checks}}
            return dict(report,status="symptom",queue_metric=metric,queue_symptom=direct[metric],
                        next_checks=checks,citations=citations)
    return report


def explain_limit(inquiry,service,metric,source):
    ref = next(k for k,v in inquiry["entries"].items() if v["service"]==service and v["source"]==source)
    inquiry["candidates"].insert(0,dict(service=service,cause="backlog",title=LIMITS[metric],
                                       support=[ref],against=[],missing=[],state="symptom",path=[]))
    if inquiry["verdict"]=="insufficient":
        inquiry["verdict"] = "symptom"


class LivePlanner(Planner):
    """Also consider a reserve that contains growth but cannot drain the queue."""
    def update(self,service,data):
        if data["at"]<=self.watermarks.get(service,-1):
            return
        super().update(service,data)
        if service in self.estimates:
            self.estimates[service]["strategy"] = "drain"
            return
        history = self.recent[service]
        if len(history)<3:
            return
        start,_,end = history
        a,b,c = (row["point"] for row in history)
        span = end["at"]-start["at"]
        if (span<5 or not a.depth<b.depth<c.depth or not a.age<b.age<c.age
                or not all(p.arrivals>p.throughput>0 for p in (a,b,c))):
            return
        limit,capacity = data["deadline"],data["capacity"]
        eta = (limit-c.age)*span/(c.age-a.age)
        if not isfinite(eta) or not SETUP<eta<=180:
            return
        arrivals = sum(p.arrivals for p in (a,b,c))/3
        throughput = sum(p.throughput for p in (a,b,c))/3
        initial = c.depth+SETUP*(arrivals-throughput)
        duration = min(CAP,180,round(eta-SETUP+60))
        plan = project(Pressure(round(initial),c.age,arrivals,throughput),duration,capacity,limit)
        if not plan or not plan["admissible"]:
            return
        # Service time for the backlog at the end of the lease. These are
        # constant-rate scenarios, not the observed age of the current head.
        passive = plan["passive_depth"]/throughput
        assisted = plan["assisted_depth"]/(throughput+capacity)
        if passive<=limit or max(initial/(throughput+capacity),assisted)>=limit:
            return
        self.estimates[service] = dict(**plan,at=data["at"],service=service,eta=round(eta,1),
            age=c.age,depth=c.depth,capacity=capacity,setup=SETUP,ref=data["ref"],
            arrivals=round(arrivals,3),throughput=round(throughput,3),strategy="contain",
            passive_wait_s=round(passive,1),assisted_wait_s=round(assisted,1))
