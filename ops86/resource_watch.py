"""Scope-bound, read-only resource warnings. No action client or workload labels."""

from collections import deque
from contextlib import closing
import json
import math
import sqlite3

from .forecasts import Forecasts


class ResourceWatch:
    def __init__(self,path,identity,limits,now=0):
        self.path,self.identity,self.limits = path,identity,dict(limits)
        self.points = deque(maxlen=32)
        # This read-only detector needs every projection, even when operator
        # notifications would be grouped on the same resource.
        self.forecasts = Forecasts(path,now,repeat_filter=False)
        self.pending = {}
        self.confirmed = {}
        self.first = {}
        self.events = []
        self.progress_at = None
        self.last = None
        self.watermark = None
        self.lost = False
        with closing(sqlite3.connect(path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS witness(at REAL,body TEXT)")

    def _event(self,kind,t,**info):
        event = dict(kind=kind,at=t,**info)
        self.events.append(event)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("INSERT INTO witness VALUES(?,?)",(t,json.dumps(event,allow_nan=False)))

    def invalidate(self):
        self.pending.clear()
        self.confirmed.clear()
        self.points.clear()
        self.last = None

    def ingest(self,identity,point,now,*,alive=True):
        if not alive:
            if identity==self.identity and not self.lost:
                self.lost = True
                self._event("vanished",now)
            self.invalidate()
            return {}
        t = point.get("measured")
        valid = (not self.lost and identity and identity==self.identity
                 and type(t) in (float,int) and 0<=now-t<=5
                 and all(type(point.get(k)) in (float,int) and math.isfinite(point[k]) and point[k]>=0
                         for k in ("memory","scratch","accepted","completed"))
                 and point["completed"]<=point["accepted"]
                 and all(type(self.limits.get(k)) in (float,int) and math.isfinite(self.limits[k])
                         and 0<self.limits[k]==point.get(k+"_limit") for k in ("memory","scratch")))
        if not valid or self.watermark is not None and t<=self.watermark:
            self.invalidate()
            return {}
        self.watermark = t
        if self.last and t-self.last["measured"]>5:
            self.invalidate()
        advancing = bool(self.last and point["completed"]>self.last["completed"])
        if self.last is None or advancing or point["completed"]==point["accepted"]:
            self.progress_at = now
        elif now-self.progress_at>=10 and (not self.events or self.events[-1]["kind"]!="stalled"):
            self._event("stalled",now)
        self.last = dict(point)
        self.points.append(dict(at=t,**{k+"_pct":100*point[k]/self.limits[k] for k in ("memory","scratch")}))
        self.forecasts.update([("trial","worker",self.points,field,limit) for field in
                               ("memory_pct","scratch_pct") for limit in (90,100)],now)
        qualifying = {}
        for risk in self.forecasts.active.values():
            key = risk["field"]
            if risk["threshold"]!=90 or risk["at"]!=t:
                continue
            if key not in self.first:
                self.first[key] = now
                self._event("watch",now,field=key,eta=risk["eta_s"])
            if (advancing and risk["value"]>=50 and risk["eta_s"]<=60
                    and self.points[-1][key]>self.points[-2][key]):
                qualifying[key] = dict(field=key,value=risk["value"],eta=risk["eta_s"],at=t)
        ready = {}
        for key,risk in qualifying.items():
            if key in self.pending and t-self.pending[key]["at"]<=5:
                if key not in self.confirmed:
                    self._event("confirmed",now,field=key,eta=risk["eta"],value=risk["value"])
                ready[key] = risk
        self.pending,self.confirmed = qualifying,ready
        return dict(ready)

    def current(self,identity,field,now):
        risk = self.confirmed.get(field)
        if identity==self.identity and risk and 0<=now-risk["at"]<=5:
            return dict(risk)
        return None
