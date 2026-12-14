"""Read-only, application-scoped reserve estimates for documented queue workers."""

from collections import deque
from math import isfinite

from .policy import Pressure, project

SETUP = 30
CAP = 300
FRESH = 10


def pressure(policy, event, window, now):
    """Use a single source interval; never guess throughput from HTTP or queue depth."""
    if not isinstance(window,dict) or set(window)!={"seconds","arrivals","completed","reserve_per_s"}:
        raise ValueError("queue_window")
    service = event["service"]
    required = policy["required"].get(service,[])
    if (policy["nodes"][service]["kind"]!="worker" or not {"queue_depth","oldest_age_s"}<=set(required)
            or not any(e["source"]==service and e["relation"]=="consumes" for e in policy["edges"])
            or event["namespace"]!=policy["namespace"] or event["version"]!=policy["nodes"][service]["version"]
            or event.get("exclude") or type(event["at"]) not in (float,int) or not 0<=now-event["at"]<=FRESH):
        raise ValueError("queue_scope")
    seconds,capacity = window["seconds"],window["reserve_per_s"]
    if (type(seconds) is not int or not 5<=seconds<=60 or
            any(type(n) is not int or not 0<=n<=10**8 for n in
                (window["arrivals"],window["completed"],event["queue_depth"])) or
            type(capacity) not in (float,int) or not 0<capacity<=10**6 or
            type(event["oldest_age_s"]) not in (int,float) or not 0<=event["oldest_age_s"]<=10**8):
        raise ValueError("queue_measure")
    point = Pressure(event["queue_depth"],event["oldest_age_s"],
                     window["arrivals"]/seconds,window["completed"]/seconds)
    rule = next(r for r in policy["checks"] if r["service"]==service and r["metric"]=="oldest_age")
    return dict(point=point,at=event["at"],capacity=capacity,deadline=rule["threshold"],ref=rule["refs"][0])


class Planner:
    def __init__(self):
        self.recent = {}
        self.estimates = {}
        self.watermarks = {}

    def invalidate(self, service, at):
        if at>=self.watermarks.get(service,-1):
            self.watermarks[service] = at
            self.recent.pop(service,None)
            self.estimates.pop(service,None)

    def update(self, service, data):
        if data["at"]<=self.watermarks.get(service,-1):
            return
        self.watermarks[service] = data["at"]
        history = self.recent.setdefault(service,deque(maxlen=3))
        if history and (not 0<data["at"]-history[-1]["at"]<=FRESH or data["capacity"]!=history[-1]["capacity"]):
            history.clear()
        history.append(data)
        self.estimates.pop(service,None)
        if len(history)<3:
            return
        point = data["point"]
        if (history[-1]["at"]-history[0]["at"]<5 or any(
                r["point"].arrivals<=r["point"].throughput or r["point"].throughput<=0 for r in history)
                or not history[0]["point"].depth<history[1]["point"].depth<point.depth
                or not history[0]["point"].age<history[1]["point"].age<point.age):
            return
        eta = (data["deadline"]-point.age)*(data["at"]-history[0]["at"])/(point.age-history[0]["point"].age)
        if not isfinite(eta) or not SETUP<eta<=180:
            return
        duration = min(CAP,round(eta-SETUP+60))
        setup_depth = point.depth+SETUP*(point.arrivals-point.throughput)
        start = Pressure(round(setup_depth),point.age,point.arrivals,point.throughput)
        plan = project(start,duration,data["capacity"],data["deadline"])
        if plan and plan["admissible"] and plan["assisted_depth"]<point.depth:
            self.estimates[service] = dict(**plan,at=data["at"],service=service,eta=round(eta,1),
                age=point.age,depth=point.depth,capacity=data["capacity"],setup=SETUP,ref=data["ref"],
                arrivals=round(point.arrivals,3),throughput=round(point.throughput,3))

    def visible(self, now):
        return [v for v in self.estimates.values() if 0<=now-v["at"]<=FRESH]
