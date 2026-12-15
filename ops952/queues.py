"""Read-only FIFO evidence. No actuator, approval or learned reference writes."""

from collections import deque
from statistics import median

from ops95.investigation import InvestigationMonitor


INTERVAL = 5
SETUP = 30


class QueueEvidence:
    def __init__(self):
        self.rows = deque(maxlen=24)
        self.last = None
        self.reason = "insufficient"

    def reset(self,reason,at):
        self.rows.clear()
        self.last = at
        self.reason = reason

    def add(self,at,depth,age,window):
        if self.last is not None and at<=self.last:
            self.reset("conflict",self.last)
            return
        if not window or window["seconds"]!=INTERVAL:
            self.reset("interval",at)
            return
        if self.last is not None and at-self.last!=INTERVAL:
            self.reset("gap",at)
        incoming,done = window["arrivals"],window["completed"]
        if self.rows and self.rows[-1]["depth"]+incoming-done!=depth:
            self.reset("inconsistent",at)
            return
        self.last = at
        self.rows.append(dict(at=at,depth=depth,age=age,incoming=incoming,done=done))

    def assess(self,now,limit):
        rows = list(self.rows)
        def result(state,**facts):
            return dict(state=state,at=self.last,limit_s=limit,authority=False,**facts)
        if self.last is None or not 0<=now-self.last<=10:
            return result("stale")
        if len(rows)<4:
            return result(self.reason)
        current = rows[-3:]
        last = current[-1]
        facts = dict(depth=last["depth"],age_s=last["age"],
                     arrivals_s=sum(r["incoming"] for r in current)/15,
                     completed_s=sum(r["done"] for r in current)/15)
        if not all(r["incoming"]>r["done"] and r["depth"]>prev["depth"] and r["age"]>prev["age"]
                   for prev,r in zip(rows[-4:],current)):
            return result("unconfirmed",**facts)
        # The reference is a contiguous earlier interval with positive
        # backlog, not a learned healthy period or a configured capacity.
        cause = "unknown"
        for end in range(len(rows)-3,6,-1):
            prior = rows[end-6:end]
            if all(r["depth"]>0 and r["done"]>0 and abs(r["incoming"]-r["done"])<=1 for r in prior):
                arrivals = median(r["incoming"] for r in prior)/INTERVAL
                throughput = median(r["done"] for r in prior)/INTERVAL
                facts.update(prior_arrivals_s=arrivals,prior_completed_s=throughput,prior_end=prior[-1]["at"])
                demand = facts["arrivals_s"]>1.15*arrivals
                slowdown = facts["completed_s"]<.85*throughput
                if demand and abs(facts["completed_s"]-throughput)<=.15*throughput:
                    cause = "demand"
                elif slowdown and abs(facts["arrivals_s"]-arrivals)<=.15*arrivals:
                    cause = "slowdown"
                break
        facts.update(cause=cause,sources=[r["at"] for r in current])
        if any(not r["done"] for r in current):
            return result("stalled",**facts)
        if last["age"]>=limit:
            return result("reached",**facts)
        # For FIFO at constant rates the head advances by throughput/arrivals
        # seconds per second. Compare this with the observed age growth.
        growth = 1-facts["completed_s"]/facts["arrivals_s"]
        measured = (last["age"]-rows[-4]["age"])/15
        if abs(growth-measured)>.2:
            return result("divergent",**facts)
        eta = (limit-last["age"])/growth-(now-self.last)
        if not 0<eta<=180:
            return result("outside",**facts)
        return result("projected",eta_s=round(eta,2),margin_s=round(eta-SETUP,2),**facts)


class QueueMonitor(InvestigationMonitor):
    def project(self,app,data):
        with self.lock:
            result = super().project(app,data)
            if result["status"] in ("rejected","unmapped"):
                return result
            service = data["service"]
            fields = data["fields"]
            if not {"queue_depth","oldest_age_s"}.intersection(fields):
                return result
            if not hasattr(app,"queue_evidence"):
                app.queue_evidence = {}
            if data["queue_window"] or service in app.queue_evidence:
                series = app.queue_evidence.setdefault(service,QueueEvidence())
                series.add(data["at"],fields.get("queue_depth"),fields.get("oldest_age_s"),data["queue_window"])
            return result

    def snapshot(self):
        with self.lock:
            view = super().snapshot()
            view["queue_evidence"] = []
            for app in self.apps.values():
                for service,series in getattr(app,"queue_evidence",{}).items():
                    rule = app.learner.base.rules[service,"oldest_age"]
                    row = series.assess(view["at"],rule["threshold"])
                    view["queue_evidence"].append(dict(row,app=app.key,service=service,refs=rule["refs"]))
            return view
