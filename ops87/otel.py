"""Small OTLP/HTTP JSON subset. Validate a batch before exposing any records."""

from collections import Counter, OrderedDict
import math
import re

from ops84.extract import fingerprint
from ops812.graph import COMPUTE
from .signals import validate_wait
from ops932.operations import resolve

FORMAT = {
    "traces": ("resourceSpans", "scopeSpans", "spans"),
    "logs": ("resourceLogs", "scopeLogs", "logRecords"),
    "metrics": ("resourceMetrics", "scopeMetrics", "metrics"),
}
GAUGES = {
    "process.cpu.utilization": ("cpu_ratio", "1"),
    "system.cpu.utilization": ("cpu_ratio", "1"),
    "db.client.connections.usage": ("db_used", "{connection}"),
    "aiops.db.wait": ("db_wait_ms", "ms"),
    "aiops.queue.depth": ("queue_depth", "{job}"),
    "aiops.queue.oldest": ("oldest_age_s", "s"),
}
MAX_BATCH = 128
HORIZON = 300


def attributes(data):
    result = {}
    for pair in data.get("attributes", []):
        key = pair["key"]
        if key in result:
            raise ValueError("Duplicate attribute")
        value = pair["value"]
        if len(value) != 1 or not isinstance(key, str):
            raise ValueError("Invalid attribute")
        result[key] = next(iter(value.values()))
    return result


def integer(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch("[0-9]{1,20}", value):
        return int(value)
    raise ValueError("Expected integer")


def identity(raw, length):
    if (not isinstance(raw, str) or len(raw) != length or not re.fullmatch("[0-9a-fA-F]+", raw)
            or not int(raw, 16)):
        raise ValueError("Invalid OTLP identifier")
    return raw.lower()


def normalize(policy, kind, body, now):
    root, group, entries = FORMAT[kind]
    events = []
    for packet in body[root]:
        resource = attributes(packet["resource"])
        service = resource["service.name"]
        version = resource["service.version"]
        namespace = resource["service.namespace"]
        node = policy["nodes"].get(service)
        if (namespace != policy["namespace"] or not node or not version or node["version"] != version
                or node["kind"] not in COMPUTE):
            raise ValueError("Wrong application or release")
        for scope in packet[group]:
            for item in scope[entries]:
                points = item["gauge"]["dataPoints"] if kind == "metrics" else [item]
                for point in points:
                    if len(events) >= MAX_BATCH:
                        raise ValueError("Batch too large")
                    end = integer(point["endTimeUnixNano" if kind == "traces" else "timeUnixNano"])
                    at = end/1e9
                    if not 0 <= now-at <= 30:
                        raise ValueError("Stale telemetry")
                    event = dict(namespace=namespace, service=service, version=version, at=at)
                    span, wait = None, None
                    if kind == "traces":
                        trace = identity(item["traceId"], 32)
                        sid = identity(item["spanId"], 16)
                        parent = identity(item["parentSpanId"], 16) if item.get("parentSpanId") else None
                        start = integer(item["startTimeUnixNano"])
                        if not 0 < start <= end or sid == parent:
                            raise ValueError("Invalid span")
                        event.update(trace=trace, duration_ms=(end-start)/1e6, id=fingerprint([kind, trace, sid]))
                        fields = attributes(item)
                        operation = None
                        if item.get("kind") in (2,"SPAN_KIND_SERVER"):
                            operation = resolve(policy,service,fields.get("http.request.method",fields.get("http.method")),
                                                fields.get("http.route"))
                            if operation:
                                event["method"],event["route"] = operation.split(" ",1)
                        status = fields.get("http.response.status_code", fields.get("http.status_code"))
                        if status is not None:
                            event["status"] = integer(status)
                            if not 100 <= event["status"] <= 599:
                                raise ValueError("Invalid HTTP status")
                        wait = fields.get("aiops.db.lock_wait_ms")
                        validate_wait(policy, service, wait, event["duration_ms"])
                        span = dict(key=fingerprint([trace,sid]), parent=fingerprint([trace,parent]) if parent else None,
                                    service=service, at=at, trace=fingerprint([namespace,trace]),
                                    content=fingerprint([service, start, end, parent, status, wait]))
                        if operation:
                            span["content"] = fingerprint([span["content"],operation])
                    elif kind == "logs":
                        text = item["body"]["stringValue"]
                        if not isinstance(text,str) or not 0 < len(text) <= 4096:
                            raise ValueError("Invalid log")
                        if item.get("traceId"):
                            event["trace"] = identity(item["traceId"], 32)
                        event.update(message=text, id=fingerprint([kind, service, end, event.get("trace"), text]))
                    else:
                        field, unit = GAUGES[item["name"]]
                        if item["unit"] != unit or ("asInt" in point) == ("asDouble" in point):
                            raise ValueError("Wrong gauge type")
                        value = integer(point["asInt"]) if "asInt" in point else point["asDouble"]
                        if (type(value) not in (float,int) or not math.isfinite(value) or not 0 <= value <= 1e12
                                or field == "cpu_ratio" and value > 1
                                or field in ("queue_depth","db_used") and not float(value).is_integer()):
                            raise ValueError("Invalid gauge")
                        event[field] = int(value) if field in ("queue_depth","db_used") else value
                        event["id"] = fingerprint([kind, service, field, end])
                    events.append((event, span, wait))
    if not events:
        raise ValueError("Empty batch")
    return sorted(events, key=lambda r:r[0]["at"])


class TraceMap:
    """Scoped in-memory joins support either arrival order and expire after five minutes."""
    def __init__(self):
        self.spans = OrderedDict()

    def prune(self, now):
        while self.spans and next(iter(self.spans.values()))["received"] < now-HORIZON:
            self.spans.popitem(last=False)

    def check(self, spans, now):
        self.prune(now)
        incoming = {}
        for span in spans:
            key = span["key"]
            previous = self.spans.get(key) or incoming.get(key)
            if previous and previous["content"] != span["content"]:
                raise ValueError("Ambiguous span identity")
            incoming[key] = span

    def add(self, span, now):
        if span["key"] in self.spans:
            return
        self.spans[span["key"]] = dict(**span, received=now)
        if len(self.spans) > 4096:
            self.spans.popitem(last=False)

    def snapshot(self, policy, now):
        self.prune(now)
        pairs = Counter()
        missing = 0
        seen = set()
        for child in self.spans.values():
            if child["at"] < now-HORIZON or not child["parent"]:
                continue
            parent = self.spans.get(child["parent"])
            if not parent or parent["at"] < now-HORIZON or parent["trace"] != child["trace"]:
                missing += 1
                continue
            key = parent["service"], child["service"]
            if key[0] != key[1] and (key,child["trace"]) not in seen:
                seen.add((key,child["trace"]))
                pairs[key] += 1
        declared = {(e["source"], e["target"]) for e in policy["edges"] if e["relation"] == "calls"}
        links = [dict(source=a,target=b,count=n,status="corroborated" if (a,b) in declared else "observed_only")
                 for (a,b),n in pairs.most_common(100)]
        return dict(links=links, missing_parents=missing, window_s=HORIZON, retained=len(self.spans))
