"""Low cardinality platform health and a strict local Prometheus export adapter."""

from collections import Counter
from math import isfinite
from threading import Lock

from ops84.extract import fingerprint
from .envelope import KINDS,prepare


GAUGES = {
    "worker_queue_depth":("queue_depth","jobs"),
    "worker_queue_oldest_seconds":("oldest_age_s","seconds"),
    "process_cpu_utilization_ratio":("cpu_ratio","ratio"),
    "db_pool_used_connections":("db_used","connections"),
    "db_pool_wait_seconds":("db_wait_ms","seconds"),
    "http_request_duration_seconds":("duration_ms","seconds"),
}


def vector(policy,body,now):
    """Import one bounded, approved sample per service/field; never accept a target URL."""
    if body["status"]!="success" or body["data"]["resultType"]!="vector":
        raise ValueError("vector")
    series = body["data"]["result"]
    if not isinstance(series,list) or not 1<=len(series)<=128:
        raise ValueError("size")
    points,seen = {},set()
    for row in series:
        if set(row)!={"metric","value"} or not isinstance(row["value"],list) or len(row["value"])!=2:
            raise ValueError("sample")
        labels = row["metric"]
        field,unit = GAUGES[labels["__name__"]]
        service = labels["service"]
        key = service,field
        if (key in seen or labels["namespace"]!=policy["namespace"] or labels["unit"]!=unit
                or labels["version"]!=policy["nodes"][service]["version"]
                or not any(r["service"]==service and r["field"]==field for r in policy["checks"])):
            raise ValueError("scope")
        seen.add(key)
        at,raw = row["value"]
        if type(at) not in (int,float) or not isinstance(raw,str) or len(raw)>64:
            raise ValueError("sample")
        value = float(raw)
        if not isfinite(value):
            raise ValueError("nonfinite")
        if field in ("queue_depth","db_used"):
            if not value.is_integer():
                raise ValueError("integer")
            value = int(value)
        if field.endswith("_ms"):
            value *= 1000
        event = points.setdefault((at,service),dict(namespace=labels["namespace"],service=service,
                                 version=labels["version"],at=at))
        event[field] = value
    result = []
    for (at,service),event in sorted(points.items()):
        event["id"] = fingerprint(["prometheus",service,float(at),sorted(event)])
        prepare(policy,event,None,None,now)
        result.append(event)
    return result


class Metrics:
    def __init__(self):
        self.lock = Lock()
        self.counts = Counter()
        self.seconds = self.lag = 0.
        self.fallbacks = self.dropped = self.depth = 0

    def note(self,kind,status,seconds=0.,lag=0.,transport="direct"):
        signal = kind if kind in KINDS else "invalid"
        status = status if status in ("rejected","duplicate","queued","quarantined","dropped") else "accepted"
        mode = "kafka" if transport=="kafka" else "direct"
        with self.lock:
            self.counts[mode,signal,status] += 1
            self.seconds += seconds
            self.lag = max(0.,lag)
            self.dropped += status=="dropped"

    def advisor(self,result):
        if result.get("status") not in ("validated","local","skipped","pending"):
            with self.lock:
                self.fallbacks += 1
        return result

    def render(self):
        with self.lock:
            lines = ["# HELP aiops_observations_total Observations by ingestion outcome.",
                     "# TYPE aiops_observations_total counter"]
            for (mode,kind,status),count in sorted(self.counts.items()):
                lines.append(f'aiops_observations_total{{transport="{mode}",signal="{kind}",status="{status}"}} {count}')
            for name,kind,value,description in (
                ("lag_seconds","gauge",self.lag,"Age of the last observation in seconds."),
                ("queue_depth","gauge",self.depth,"Observations pending live delivery."),
                ("dropped_total","counter",self.dropped,"Events discarded by the transport."),
                ("advisor_fallbacks_total","counter",self.fallbacks,"Requests using a local fallback."),
                ("processing_seconds_total","counter",self.seconds,"Total time spent processing observations."),
                ("processing_observations_total","counter",sum(self.counts.values()),"Processing operations.")):
                lines.extend((f"# HELP aiops_{name} {description}",f"# TYPE aiops_{name} {kind}",f"aiops_{name} {value}"))
            return "\n".join(lines)+"\n"
