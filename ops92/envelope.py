"""The only broker payload: a scoped, masked observation, never a document or log body."""

import math
import re

from ops84.extract import fingerprint
from ops84.stream import Monitor as Contract
from ops85.patterns import template
from ops85.stream import FLAGS
from ops87.signals import validate_wait
from ops9.shadow import pressure
from ops932.operations import alias,resolve

KINDS = ("logs","metrics","traces","business","change")
PROBE_ERRORS = ("Connexion impossible","Délai de connexion dépassé")


def prepare(policy,record,span,lock_wait,received_at,*,probe_error=None):
    if not isinstance(record,dict) or type(received_at) not in (int,float) or not math.isfinite(received_at):
        raise ValueError("schema")
    source = dict(record)
    method,route = source.pop("method",None),source.pop("route",None)
    kind = source.pop("kind",None)
    flags = source.pop("exclude",[])
    if not isinstance(flags,list) or any(not isinstance(v,str) or v not in FLAGS for v in flags):
        raise ValueError("invalid_exclusion")
    window = source.pop("queue_window",None)
    if "queue_window" in record:
        try:
            pressure(policy,source,window,received_at)
        except (KeyError,TypeError,OverflowError,StopIteration,ValueError):
            raise ValueError("queue_window") from None
    if probe_error is not None and probe_error not in PROBE_ERRORS:
        raise ValueError("probe")
    # Reuse the exact V8.4 scope, field, signature and time validation without
    # mutating the live projection or consulting any future observations.
    validator = Contract(policy)
    result = validator.ingest(source,received_at)
    if result["status"]=="rejected":
        raise ValueError(result["reason"])
    source_id,safe = next(iter(validator.events.items()))
    service = safe["service"]
    validate_wait(policy,service,lock_wait,safe["fields"].get("duration_ms"))
    inferred = "traces" if span is not None else "logs" if "message" in source or "code" in source else "metrics"
    if "kind" not in record:
        kind = inferred
    if kind not in KINDS or kind!=inferred and kind not in ("business","change"):
        raise ValueError("kind")
    if kind in ("business","change") and (kind not in policy.get("auxiliary",[]) or span is not None):
        raise ValueError("unmapped_kind")
    if span is not None:
        if (not isinstance(span,dict) or set(span)!={"key","parent","service","at","trace","content"}
                or not safe["trace"] or span["service"]!=service or span["at"]!=safe["at"]
                or "duration_ms" not in safe["fields"]
                or span["trace"]!=fingerprint([policy["namespace"],source["trace"]])
                or any(not isinstance(s,str) or not re.fullmatch("[0-9a-f]{64}",s)
                       for s in (span["key"],span["trace"],span["content"],
                                 span["key"] if span["parent"] is None else span["parent"]))):
            raise ValueError("span")
        span = dict(span)
    shape = template(source.get("message") or source.get("code",""))
    if safe["unmatched"] and not shape:
        shape = "<*>"
    data = dict(schema=1,namespace=policy["namespace"],contract=validator.ref,service=service,
                version=source["version"],kind=kind,source_id=source_id,at=safe["at"],
                fields=safe["fields"],exclude=sorted(set(flags)),trace=safe["trace"],span=span,
                lock_wait=lock_wait,code=safe["code"],shape=shape,queue_window=window,probe_error=probe_error)
    operation = resolve(policy,service,method,route)
    if operation and not probe_error and ("status" in safe["fields"] or "duration_ms" in safe["fields"]):
        data.update(schema=2,operation_id=alias(validator.ref,service,operation))
    return dict(data,received_at=received_at,digest=fingerprint(data))


def as_record(data):
    """Use the same aliases in direct, broker and isolated historical projections."""
    event = dict(namespace=data["namespace"],service=data["service"],version=data["version"],
                 id=data["source_id"],at=data["at"],exclude=data["exclude"],**data["fields"])
    for k,v in (("message",data["shape"]),("code",data["code"]),("trace",data["trace"]),
                ("queue_window",data["queue_window"])):
        if v is not None:
            event[k] = v
    return event
