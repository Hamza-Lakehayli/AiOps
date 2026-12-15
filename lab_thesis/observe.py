"""Read-only observer for disposable worker pairs. No planned outcomes in sensor inputs."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from lab_readiness.controller import POLICY,SCOPE,EPOCH
from ops86.monitor import Monitor
from ops86.resource_watch import ResourceWatch
from .stack import pair
from .workload import measure,state


class Target:
    def __init__(self,root,identity):
        self.identity = identity
        self.now = 0
        self.monitor = Monitor(root,18794,lambda:EPOCH+self.now)
        self.monitor.register("render","Rendu",None,POLICY)
        self.app = self.monitor.apps["render"]
        self.app.learner.clock = self.app.learner.journal.clock = self.monitor.clock
        self.watch = ResourceWatch(root/"resources.sqlite",identity,dict(memory=256*2**20,scratch=64*2**20))
        self.previous = None
        self.reserve = None
        self.exit = None
        self.timeline = []
        self.last_observation = None
        self.last_queue = None

    def observe(self,t,frame,alive):
        self.now = frame["elapsed"]
        if not alive or self.watch.lost:
            self.reserve = None
            self.watch.ingest(self.identity,frame,self.now,alive=False)
            return
        # Queue counters are sampled independently by the orders observer.
        # A worker still processing a 1 s job may repeat a fresh heartbeat.
        queue_at = frame.get("queue_at",frame["measured"])
        if (not 0<=self.now-frame["measured"]<=5 or not -.5<=self.now-queue_at<=5
                or self.last_observation is not None and frame["measured"]<self.last_observation
                or self.last_queue is not None and queue_at<=self.last_queue):
            self.reserve = self.previous = None
            self.watch.invalidate()
            self.app.planner.invalidate("rendu",EPOCH+self.now)
            return
        self.last_observation = frame["measured"]
        self.last_queue = queue_at
        if t%2==0:
            self.watch.ingest(self.identity,frame,self.now)
        if t%5==0:
            depth = frame["accepted"]-frame["completed"]
            event = dict(service="rendu",namespace=SCOPE,version="v3",id=str(t),at=EPOCH+self.now,
                         queue_depth=depth,oldest_age_s=frame["oldest"])
            if self.previous and 4<=self.now-self.previous["elapsed"]<=6 and 0<=self.now-frame["measured"]<=5:
                event["queue_window"] = dict(seconds=5,reserve_per_s=1,
                    arrivals=frame["accepted"]-self.previous["accepted"],
                    completed=frame["completed"]-self.previous["completed"])
            self.previous = frame
            result = self.monitor.ingest(self.app,event)
            if result["status"]=="rejected":
                self.reserve = self.previous = None
                self.app.planner.invalidate("rendu",EPOCH+self.now)
                return
            self.reserve = next(iter(self.monitor.snapshot()["reserve_estimates"]),None)
            if self.reserve and not any(e["kind"]=="queue" for e in self.timeline):
                self.timeline.append(dict(kind="queue",at=self.now,eta=self.reserve["eta"],
                                          strategy=self.reserve["strategy"]))
            if self.monitor.active and not any(e["kind"]=="incident" for e in self.timeline):
                case = self.monitor.active["render","rendu"]
                self.timeline.append(dict(kind="incident",at=self.now,reason=case["reason"]))


class Shadow:
    def __init__(self,root,arms):
        self.targets = [Target(root/str(i),arm.identity) for i,arm in enumerate(arms)]

    def __call__(self,run,i,arm,t,frame,proc):
        target = self.targets[i]
        if not target.exit and frame["elapsed"]-frame["measured"]>5:
            target.exit = state(arm)
        target.observe(t,frame,not target.exit)


def shadow():
    for mode in ("memory","scratch"):
        with TemporaryDirectory() as d,pair(mode) as (arms,_):
            observer = Shadow(Path(d),arms)
            run,results = measure(arms,4104,[i/2 for i in range(240)],130,observer)
            for target,r in zip(observer.targets,results,strict=True):
                warning = next((e["at"] for e in target.watch.events if e["kind"]=="confirmed"
                                and e["field"]==mode+"_pct"),None)
                lead = r["exit_at"]-warning if warning is not None and r["exit_at"] is not None else None
                latencies = sorted(1000*(row["at"]-row["sent"]) for row in r["responses"])
                print(json.dumps(dict(mode=mode,warning=warning,exit_at=r["exit_at"],lead=lead,
                                      response_p95_ms=latencies[(95*len(latencies)-1)//100],
                                      oom=r["oom"],enospc=r["enospc"],completed=len(r["outputs"]),actions=0)),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shadow",required=True,action="store_true")
    parser.parse_args()
    shadow()
