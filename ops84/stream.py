"""One local, bounded, zero-history session. Never persist or forward raw events."""

from collections import OrderedDict
from datetime import datetime
import json
import math
import os
import re
import time

from ops812.graph import COMPUTE, paths
from .extract import fingerprint
from .policy import FIELDS

FIELDS_IN = set(FIELDS.values())
ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
AGGREGATES = {"latency_p95", "error_rate"}


class Monitor:
    def __init__(self, policy):
        if policy["authority"] or policy["history_required"] or policy["learning"]:
            raise ValueError("Not a cold-start contract")
        self.policy = policy
        self.ref = fingerprint(policy)
        self.events = OrderedDict()
        self.codes = {(f["node"], f["code"]):f for f in policy["signatures"]}
        self.rules = {(f["service"], f["metric"]):f for f in policy["checks"]}
        self.links = [(f["source"], f["relation"], f["target"]) for f in policy["edges"]]
        self.last = 0
        self.truncated_until = 0

    def reject(self, reason):
        return dict(status="rejected", reason=reason, authority=False)

    def ingest(self, record, now=None):
        now = time.time() if now is None else now
        if not isinstance(record, dict) or not {"namespace","id","at","service","version"} <= record.keys():
            return self.reject("schema")
        if set(record)-({"namespace","id","at","service","version","trace","message","code"} | FIELDS_IN):
            return self.reject("schema")
        if record["namespace"] != self.policy["namespace"]:
            return self.reject("scope")
        name = record["service"]
        node = self.policy["nodes"].get(name) if isinstance(name, str) else None
        if not node or node["kind"] not in COMPUTE:
            return self.reject("service")
        if not node["version"] or record["version"] != node["version"]:
            return self.reject("version")
        at = record["at"]
        if isinstance(at, str):
            try:
                stamp = datetime.fromisoformat(at)
                if stamp.tzinfo is None:
                    return self.reject("clock")
                at = stamp.timestamp()
            except (ValueError, OverflowError, OSError):
                return self.reject("clock")
        if (type(at) not in (int,float) or not 0 <= at <= now or now-at > self.policy["defaults"]["max_age_s"]
                or now < self.last):
            return self.reject("clock")
        if any(not isinstance(record[k], str) or not ID.fullmatch(record[k])
               for k in ("id", "trace", "code") if k in record):
            return self.reject("identifier")
        message = record.get("message", "")
        if not isinstance(message, str) or len(message) > 4096:
            return self.reject("message")
        matches = {token for token in re.findall(r"[A-Za-z][A-Za-z0-9_.-]*", message.rstrip("."))
                   if (name,token) in self.codes}
        if "code" in record:
            matches.add(record["code"])
        if len(matches) > 1:
            return self.reject("ambiguous_code")
        code = next(iter(matches), None)
        unmatched = bool((message or code) and (name,code) not in self.codes)
        if (name,code) not in self.codes:
            code = None
        fields = {k:record[k] for k in FIELDS_IN if k in record}
        for key, value in fields.items():
            if (type(value) not in (float,int) or not 0 <= value <= 10**12
                    or key in ("status", "db_used", "queue_depth") and type(value) is not int
                    or key == "status" and not 100 <= value <= 599 or key == "cpu_ratio" and value > 1):
                return self.reject("invalid_measurement")
        if not fields and not code and not message and "code" not in record:
            return self.reject("empty")
        # No log body, raw correlation key or unknown code enters the retained window.
        key = fingerprint([self.ref, name, record["id"]])
        trace = fingerprint([self.ref, record["trace"]]) if "trace" in record else None
        event = dict(at=at, service=name, code=code, trace=trace, fields=fields, unmatched=unmatched)
        event["ref"] = fingerprint([key, event])
        while self.events and next(iter(self.events.values()))["received"] <= now-60:
            self.events.popitem(last=False)
        if key in self.events:
            return self.reject("duplicate" if self.events[key]["ref"] == event["ref"] else "id_conflict")
        if len(self.events) >= self.policy["defaults"]["max_events"]:
            _, removed = self.events.popitem(last=False)
            self.truncated_until = max(self.truncated_until, removed["at"]+60)
        self.events[key] = dict(**event, received=now)
        self.last = now
        return self.explain(event, now)

    def explain(self, trigger, now):
        name, trace = trigger["service"], trigger["trace"]
        linked = paths([edge for edge in self.links if edge[1] == "calls"], name)
        targets = {name}
        if trace:
            targets.update(e["service"] for e in self.events.values()
                           if e["trace"] == trace and e["service"] in linked and now-e["at"] <= 30)
        evidence, results, signatures = {}, {}, []
        required = {s:set(self.policy["required"].get(s, [])) for s in sorted(targets)}
        rows = {s:[] for s in targets}
        for event in self.events.values():
            if event["service"] in targets and now-60 < event["at"] <= now:
                rows[event["service"]].append(event)
        for service in sorted(targets):
            recent = [r for r in rows[service] if now-r["at"] <= 30]
            for row in recent:
                if row["code"] and (row["ref"] == trigger["ref"] or trace and row["trace"] == trace):
                    required[service].discard("code")
                    signature = self.codes[service,row["code"]]
                    signatures.append(dict(service=service, code=row["code"], description=signature["description"],
                                           document=signature["ref"], event=row["ref"]))
            for (owner, metric), rule in self.rules.items():
                if owner != service:
                    continue
                field = rule["field"]
                samples = [r for r in rows[service] if field in r["fields"] and now-r["at"] < rule["window_s"]]
                if metric not in AGGREGATES:
                    # Service-wide gauges can corroborate any request. Request-specific
                    # measurements cannot be borrowed from a different trace.
                    eligible = [r for r in samples if r["trace"] is None or r["trace"] == trace]
                    samples = sorted(eligible, key=lambda r:(r["at"], r["received"]))[-1:]
                if (len(samples) < rule["minimum"] or not any(now-r["at"] <= 30 for r in samples)
                        or metric in AGGREGATES and now < self.truncated_until):
                    required[service].add(field)
                    continue
                required[service].discard(field)
                values = [r["fields"][field] for r in samples]
                if metric == "latency_p95":
                    value = sorted(values)[math.ceil(.95*len(values))-1]
                elif metric == "error_rate":
                    value = sum(v >= 500 for v in values)/len(values)
                else:
                    value = values[-1]
                breach = value >= rule["threshold"] if rule["breach"] == ">=" else value > rule["threshold"]
                ref = fingerprint([self.ref, service, metric, [s["ref"] for s in samples]])
                evidence[ref] = dict(service=service, metric=metric, observed=value, count=len(samples),
                                     threshold=rule["threshold"], comparator=rule["breach"], breach=breach,
                                     first=min(r["at"] for r in samples), last=max(r["at"] for r in samples),
                                     documents=rule["refs"])
                results[service,metric] = ref
        return self.assess(trigger, now, targets, linked, evidence, results, required, signatures)

    def assess(self, trigger, now, targets, linked, evidence, results, required, signatures):
        candidates = []
        def propose(service, cause, metrics):
            keys = [(service, m) for m in metrics]
            if not any(k in self.rules for k in keys):
                return
            support, against, missing = [], [], []
            for key in keys:
                ref = results.get(key)
                if not ref:
                    missing.append(FIELDS[key[1]])
                elif evidence[ref]["breach"]:
                    support.append(ref)
                else:
                    against.append(ref)
            if cause == "pool_pressure" and len(support) == 2:
                if abs(evidence[support[0]]["last"]-evidence[support[1]]["last"]) > 5:
                    missing.append("simultaneous_readings")
            candidates.append(dict(service=service, cause=cause, support=support, against=against, missing=missing,
                                   status="opposed" if against else "incomplete" if missing else "supported"))

        for service in sorted(targets):
            propose(service, "pool_pressure", ["db_limit", "db_wait"])
            propose(service, "cpu_pressure", ["cpu"])
            propose(service, "backlog", ["queue_depth", "oldest_age"])
            for metric in ("latency_p95", "timeout", "error_rate"):
                propose(service, metric, [metric])
        supported = [c for c in candidates if c["status"] == "supported"]
        mechanisms = [c for c in supported if c["cause"] in ("pool_pressure","cpu_pressure","backlog")]
        affected = {c["service"] for c in supported} | {s["service"] for s in signatures}
        locations = {c["service"] for c in mechanisms} or affected
        focus = next(iter(locations)) if len(locations) == 1 else None
        if len(mechanisms) > 1 or len(locations) > 1:
            status, cause = "conflicting", None
        elif mechanisms:
            status, cause = "suspected", mechanisms[0]["cause"]
        elif supported or signatures:
            status, cause = "symptom", None
        elif trigger["unmatched"] or not evidence or any(required[s]-{"code"} for s in targets):
            status, cause = "unknown", None
        else:
            status, cause = "within_observed_limits", None
        document_refs = {r for item in evidence.values() for r in item["documents"]}
        document_refs.update(item["document"] for item in signatures)
        next_checks = [f for f in self.policy["instructions"] if f["node"] in affected]
        document_refs.update(f["ref"] for f in next_checks)
        path = linked.get(focus, [trigger["service"]] if focus else [])
        hops = set(zip(path, path[1:]))
        document_refs.update(e["ref"] for e in self.policy["edges"]
                             if (e["source"],e["target"]) in hops and e["relation"] == "calls")
        return dict(status=status, contract=self.ref, namespace=self.policy["namespace"], at=now,
                    trigger=trigger["ref"], unmatched_log=trigger["unmatched"], location=focus, possible_mechanism=cause,
                    underlying_trigger="unverified", declared_path=path, correlated_services=sorted(targets),
                    potential_impact=paths(self.links, focus, reverse=True) if focus else {},
                    evidence=evidence, signatures=signatures, hypotheses=candidates, next_checks=next_checks,
                    missing={s:sorted(fields) for s,fields in required.items() if fields},
                    citations={r:self.policy["references"][r] for r in sorted(document_refs)},
                    truncated=now < self.truncated_until, authority=False)


def records(stream, limit, follow=False):
    """Yield complete UTF-8 lines. A followed file starts at the initial end, never its history."""
    if follow:
        stream.seek(0, 2)
    pending = b""
    overflow = False
    while True:
        chunk = stream.readline(limit+1)
        if not chunk:
            if follow:
                if stream.tell() > os.fstat(stream.fileno()).st_size:
                    pending, overflow = b"", False
                    stream.seek(0)
                time.sleep(.15)
                continue
            if not pending and not overflow:
                return
        if len(pending)+len(chunk) > limit:
            overflow = True
        elif not overflow:
            pending += chunk
        if chunk and not chunk.endswith(b"\n"):
            continue
        try:
            yield None if overflow else json.loads(pending.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            yield None
        pending, overflow = b"", False
