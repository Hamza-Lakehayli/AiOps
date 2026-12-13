"""Point-in-time views. Event time and the time a projection was committed both matter."""

from collections import defaultdict
from datetime import datetime
import json
import math

from .store import connect

WIDTHS = (60, 300, 900)


def percentile(values, fraction=.95):
    if not values:
        return None
    return sorted(values)[math.ceil(len(values)*fraction)-1]


def quality(times, tick, width, since):
    if tick-since < width:
        return "cold_start"
    if not times:
        return "unavailable"
    if tick-max(times)>10:
        return "stale"
    buckets = {int((tick-t-1e-6)//5) for t in times if tick-width<=t<tick}
    return "ready" if len(buckets) >= math.ceil(.9*width/5) else "partial"


def build(rows, tick, since, services):
    """Input is (received, available, event), already constrained to one scope."""
    distinct = {}
    for received, available, event in rows:
        at = datetime.fromisoformat(event["at"]).timestamp()
        if (event["service"] not in services or not tick-900 <= at < tick
                or not received <= available <= tick or not -5 <= received-at <= 30 or available-at>30):
            continue
        key = event["service"], event["id"]
        if key not in distinct or available < distinct[key][0]:
            distinct[key] = (available, at, event)
    ordered = sorted(distinct.values(), key=lambda r:(r[1], r[2]["id"]))
    heartbeats = defaultdict(list)
    windows = {w:dict(metrics=defaultdict(list), spans=defaultdict(list), business=[], gaps=set()) for w in WIDTHS}
    for _, at, event in ordered:
        service, kind, data = event["service"], event["kind"], event["data"]
        if kind == "metric" and data["name"] == "heartbeat" and data["value"] == 1:
            heartbeats[service].append(at)
        for width, view in windows.items():
            if at < tick-width:
                continue
            if kind == "metric":
                view["metrics"][service,data["name"]].append((at,data["value"]))
            elif kind == "span":
                view["spans"][service].append(data)
            elif kind == "business":
                view["business"].append((at, service, data))
            elif kind == "log" and data["code"] == "gap":
                view["gaps"].add(service)
    for width, view in windows.items():
        view["quality"] = {s:quality(heartbeats[s],tick,width,since) for s in services}
        for service in view["gaps"]:
            view["quality"][service] = "partial"
        view["latency"] = {s:percentile([d["duration_ms"] for d in spans if d["result"]=="ok"])
                           for s,spans in view["spans"].items()}
    return windows


class SignalWindows:
    def __init__(self, path, services):
        self.path = path
        self.services = tuple(sorted(services))
        if not self.services:
            raise ValueError("Missing registered services")

    def snapshot(self, scope, tick):
        placeholders = ",".join("?" for _ in self.services)
        with connect(self.path) as db:
            since = db.execute("SELECT MIN(received) FROM outbox WHERE scope=?", (scope,)).fetchone()[0]
            rows = db.execute(f"""SELECT o.received,p.available,o.payload FROM outbox o
                JOIN projection p ON p.seq=o.seq WHERE o.scope=? AND o.service IN ({placeholders})
                AND o.received>=? AND o.received<=? AND p.available<=?""",
                              (scope,*self.services,tick-905,tick,tick)).fetchall()
        return build(((r[0],r[1],json.loads(r[2])) for r in rows), tick, since if since is not None else tick,
                     self.services)


def series(windows, width, name, service="fulfilment"):
    return windows[width]["metrics"].get((service,name), [])


def gauge(windows, name, service="fulfilment"):
    values = series(windows,60,name,service)
    return values[-1][1] if values else None
