"""Trial-only state machine. Decisions have no route to an operational worker."""

from collections import deque
from pathlib import Path
from threading import RLock
from uuid import uuid4

from ops84.policy import compile_policy
from ops86.monitor import Monitor
from ops9.shadow import SETUP, CAP, FRESH


EPOCH = 1800000000
SCOPE = "study/lab/export/renderer"
POLICY = compile_policy([Path("knowledge/cold-start/renderer.md")],SCOPE)
assert any(r["metric"]=="oldest_age" and r["threshold"]==90 and r["breach"]==">" for r in POLICY["checks"])


class Controller:
    def __init__(self,home,arm="candidate"):
        if arm not in ("candidate","feedback","reactive","passive"):
            raise ValueError("unknown policy")
        self.arm = arm
        self.time = 0
        self.monitor = None
        if arm=="candidate":
            # FIFO-1 was registered against the original joint detector and drain-only policy.
            self.monitor = Monitor(home,18790,lambda:EPOCH+self.time,legacy_fifo=True)
            self.monitor.register("render","Rendu",None,POLICY)
            self.app = self.monitor.apps["render"]
            self.app.learner.clock = self.app.learner.journal.clock = self.monitor.clock
        self.trial = uuid4().hex
        self.lock = RLock()
        self.history = deque(maxlen=3)
        self.timeline = []
        self.state = "observing"
        self.offer = None
        self.healthy = 0
        self.activation = self.approval = self.withdrawal = self.detected = None
        self.reason = None

    def _event(self,stage,at):
        self.timeline.append((stage,at))

    def _estimate(self):
        if not self.history or self.arm=="passive":
            return None
        at,p = self.history[-1]
        if self.arm=="candidate":
            rows = self.monitor.snapshot()["reserve_estimates"]
            return next((r for r in rows if r["service"]=="rendu" and r["app"]=="render"
                         and r["at"]==EPOCH+at and r["eta"]>SETUP),None)
        if self.arm=="feedback":
            if len(self.history)<3:
                return None
            points = [q for _,q in self.history]
            if not (all(q["arrivals"]>q["completed"]>0 for q in points)
                    and points[0]["depth"]<points[1]["depth"]<points[2]["depth"]):
                return None
        elif not p["late"] or not p["depth"]:
            return None
        return dict(worker_seconds=CAP)

    def observe(self,t,p,version="v3",capacity=1):
        with self.lock:
            if t<=self.time:
                return
            self.time = t
            if self.history and t-self.history[-1][0]>FRESH:
                self.history.clear()
                if self.state!="observing":
                    self.stop(t,"gap")
            if p is None or version!="v3" or capacity!=1:
                self.history.clear()
                if self.state!="observing":
                    self.stop(t,"gap")
                return
            self.history.append((t,p))
            if self.monitor:
                record = dict(namespace=SCOPE,service="rendu",version=version,id=str(t),at=EPOCH+t,
                              queue_depth=p["depth"],oldest_age_s=p["age"],
                              queue_window=dict(seconds=5,arrivals=p["arrivals"],completed=p["completed"],reserve_per_s=capacity))
                if self.monitor.ingest(self.app,record)["status"]=="rejected":
                    self.stop(t,"rejected")
                    return
                if self.monitor.active and self.detected is None:
                    self.detected = t
            if self.state=="active":
                if p["reserve_done"]>self.last_done:
                    self.last_progress,self.last_done = t,p["reserve_done"]
                prev = self.history[-2][1] if len(self.history)>1 else p
                healthy = (p["depth"]<prev["depth"] and p["age"]<prev["age"] and p["depth"]<80
                           and p["age"]<90 and p["arrivals"]<=5)
                self.healthy = self.healthy+1 if healthy else 0
                if not p["depth"] or self.healthy>=3:
                    self.stop(t,"drained" if not p["depth"] else "healthy")
                elif t-self.last_progress>=10:
                    self.stop(t,"no_progress")
                elif t>=self.until:
                    self.stop(t,"expired")
                return
            if self.state=="stopped":
                return
            estimate = self._estimate()
            if not estimate:
                if self.state!="observing":
                    self.stop(t,"contradicted")
                return
            if self.state=="observing":
                self._event("signal",t)
                self.offer = (self.trial,SCOPE,"rendu",version,t)
                self.state = "offered"
                self._event("offer",t)
            elif self.state=="setup" and t>=self.approval+SETUP:
                self.state = "active"
                self.activation = self.last_progress = t
                self.last_done = p["reserve_done"]
                self.until = t+min(CAP,self.budget,estimate["worker_seconds"])
                self._event("active",t)

    def decide(self,offer,t,approve):
        with self.lock:
            if self.state!="offered" or offer!=self.offer:
                return False
            estimate = self._estimate()
            if not approve or not 0<=t-self.time<=FRESH or not estimate or t-offer[-1]>60:
                self.stop(t,"declined" if not approve else "expired")
                return False
            self.approval,self.budget,self.state = t,estimate["worker_seconds"],"setup"
            self._event("approved",t)
            self._event("setup",t)
            return True

    def stop(self,t,reason):
        with self.lock:
            if self.state!="stopped":
                self.withdrawal,self.state,self.reason = t,"stopped",reason
                self._event(reason,t)
