"""Independent visibility and service indicators for a read-only shadow consumer."""

from collections import Counter,deque
from math import ceil

from ops7.rules import Condition, FAMILIES
from .observations import STEP,quality


def status(visibility,condition,*,forecast=False,anomaly=False):
    if visibility=="unknown" or condition=="unknown":
        return "unknown"
    if condition=="confirmed":
        return "critical"
    if visibility=="partial":
        return "degraded_visibility"
    if forecast:
        return "at_risk"
    if anomaly or condition in ("degraded","recovering"):
        return "anomalous"
    return "healthy"


def _volume(observed,bins):
    # Lower-volume extrapolation is an advisory signal only.
    return observed>=50 if bins>=11 else observed>=30 and observed*12>=50*bins


class Detector:
    """One ordered five-second series per service group. No label or fault inputs."""
    def __init__(self):
        self.states={k:Condition() for k in FAMILIES}
        self.rows=deque(maxlen=180)
        self.calls=deque(maxlen=12)
        self.late=deque()
        self.last_worker=self.last_gateway=None
        self.worker_count=0

    def update(self,row):
        if self.rows and row.end!=self.rows[-1].end+STEP:
            raise ValueError("Missing periods must be explicit")
        t=row.end
        if len(self.rows)==180:
            self.worker_count-=self.rows[0].worker
        self.rows.append(row)
        self.calls.append(row.calls)
        if row.calls is not None:
            self.last_gateway=t
        if row.worker:
            self.worker_count+=1
            self.last_worker=row
            for done,elapsed in row.finished:
                if elapsed>120:
                    self.late.append(done-elapsed)
        while self.late and self.late[0]<t-420:
            self.late.popleft()
        count=sum(c is not None for c in self.calls)
        gq=quality(count,12,t-self.last_gateway+STEP if self.last_gateway is not None else None)
        wq=quality(self.worker_count,180,t-self.last_worker.end+STEP if self.last_worker else None)
        if len(self.calls)<12:
            gq="unknown"
        if len(self.rows)<180:
            wq="unknown"
        error=latency=delay=None
        n=success=due=0
        if gq!="unknown":
            durations=sorted(ms for calls in self.calls if calls for code,ms in calls if 200<=code<300)
            n=sum(len(calls) for calls in self.calls if calls)
            success=len(durations)
            if _volume(n,count):
                error=(n-success)/n
            if _volume(success,count):
                latency=durations[ceil(.95*success)-1]
        if wq!="unknown":
            # For a single FIFO only, jobs admitted *after* the oldest still
            # pending job are also pending. Count whole witnessed bins only.
            oldest=self.last_worker
            due_rows=list(self.rows)[-84:-24]
            due=sum(r.arrivals for r in due_rows if r.worker)
            if due>=20 and sum(r.worker for r in due_rows)>=36:
                cutoff=oldest.end-oldest.age
                overdue=sum(r.arrivals for r in due_rows if r.worker and r.end-STEP>=cutoff) if oldest.depth else 0
                completed_late=sum(t-420<=a<t-120 for a in self.late)
                # A missing acceptance can inflate a ratio; suppress inconsistent samples.
                if overdue+completed_late<=due:
                    delay=(overdue+completed_late)/due
        outputs=[]
        for name,value,volume,vis in (("checkout_errors",error,n,gq),("checkout_latency",latency,success,gq),
                                      ("fulfilment_delay",delay,due,wq)):
            d=self.states[name].update(name,t,value,volume)
            d.update(visibility=vis,status=status(vis,d["state"]))
            outputs.append(d)
        return outputs


def monitor(rows,warmup=900):
    detector=Detector()
    result={name:dict(pages=[],seconds=0,visibility=Counter()) for name in FAMILIES}
    for row in rows:
        for item in detector.update(row):
            if row.end<=warmup:
                continue
            out=result[item["family"]]
            out["visibility"][item["visibility"]]+=STEP
            if item["value"] is not None:
                out["seconds"]+=STEP
            if item["state"]=="confirmed" and (item["confirmed"]==row.end or
                    not out["pages"] or row.end+1-out["pages"][-1]>=900):
                out["pages"].append(row.end+1)
    return result
