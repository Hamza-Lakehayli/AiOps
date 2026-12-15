"""Same masked observations on both log paths and the same OTLP pairs on both trace paths."""

import base64
import json
import re

from ops7.profile import ROOT
from ops84.policy import compile_policy
from ops92.envelope import prepare
from ops92.outbox import encode
from .fixtures import LOKI,TRACING
from .metadata import TENANTS


DOC = ROOT/"knowledge/cold-start/dispatch.md"


def logs(tenant,start,count=50):
    policy = compile_policy([DOC],"study/lab/storage/"+tenant)
    batch = []
    for i in range(count):
        at = start+i
        event = dict(namespace=policy["namespace"],id=str(i),service="routing",version="v3",at=at,
                     message="ERROR DB_ACQUIRE_TIMEOUT synthetic-private-value",db_used=24)
        data = prepare(policy,event,None,None,at+.25)
        batch.append((at+1,data))
    return policy,batch


def headers(tenant):
    if tenant not in TENANTS:
        raise ValueError("Unknown fixture")
    return {"X-Scope-OrgID":tenant,"Accept":"application/json"}


def push_logs(client,tenant,batch):
    values = [[str(at*10**9),encode(data).decode()] for at,data in batch]
    client.post(LOKI+"/loki/api/v1/push",headers=headers(tenant),
                json={"streams":[{"stream":{"job":"storage93"},"values":values}]}).raise_for_status()


def query_logs(client,tenant,start,until):
    params = dict(query='{job="storage93"}',start=start*10**9,end=until*10**9+1,
                  limit=101,direction="forward")
    reply = client.get(LOKI+"/loki/api/v1/query_range",headers=headers(tenant),params=params)
    streams = reply.raise_for_status().json()["data"]["result"]
    return [(int(at)/10**9,json.loads(line)) for stream in streams for at,line in stream["values"]]


def pair(tenant,i,start):
    """Trace, service, span, parent, start ns, end ns; IDs collide between tenants."""
    trace = f"{2**124+i:032x}"
    origin = (start+i)*10**9
    parent = f"{i*2+1:016x}"
    return [(trace,tenant+"-api",parent,"",origin,origin+80000000),
            (trace,tenant+"-db",f"{i*2+2:016x}",parent,origin+1000000,origin+51000000)]


def push_trace(client,engine,tenant,spans):
    port,_ = TRACING[engine][tenant]
    resources = []
    for trace,service,uid,parent,begin,end in spans:
        span = dict(traceId=trace,spanId=uid,name="read",kind=2,
                    startTimeUnixNano=str(begin),endTimeUnixNano=str(end))
        if parent:
            span["parentSpanId"] = parent
        attrs = [dict(key="service.name",value=dict(stringValue=service))]
        resources.append(dict(resource=dict(attributes=attrs),scopeSpans=[dict(spans=[span])]))
    reply = client.post(f"http://127.0.0.1:{port}/v1/traces",headers=headers(tenant),
                        json=dict(resourceSpans=resources))
    reply.raise_for_status()
    if reply.content and int(reply.json().get("partialSuccess",{}).get("rejectedSpans",0)):
        raise ValueError("Incomplete trace ingestion")


def hex_id(value,width):
    if not value:
        return ""
    if re.fullmatch(f"[a-fA-F0-9]{{{width}}}",value):
        return value.lower()
    return base64.b64decode(value,validate=True).hex()


def tempo_spans(body):
    for batch in body.get("batches",body.get("resourceSpans",[])):
        service = next(a["value"]["stringValue"] for a in batch["resource"]["attributes"]
                       if a["key"]=="service.name")
        for scope in batch["scopeSpans"]:
            for span in scope["spans"]:
                yield (hex_id(span["traceId"],32),service,hex_id(span["spanId"],16),
                       hex_id(span.get("parentSpanId"),16),int(span["startTimeUnixNano"]),
                       int(span["endTimeUnixNano"]))


def jaeger_spans(body):
    for trace in body["data"] or []:
        for span in trace["spans"]:
            service = trace["processes"][span["processID"]]["serviceName"]
            refs = span.get("references") or []
            if len(refs)>1 or any(r["refType"]!="CHILD_OF" or r["traceID"]!=span["traceID"] for r in refs):
                raise ValueError("Unexpected trace relation")
            yield (span["traceID"],service,span["spanID"],refs[0]["spanID"] if refs else "",
                   span["startTime"]*1000,(span["startTime"]+span["duration"])*1000)


def query_trace(client,engine,tenant,trace):
    if not re.fullmatch("[0-9a-f]{32}",trace):
        raise ValueError("Invalid fixture ID")
    _,port = TRACING[engine][tenant]
    reply = client.get(f"http://127.0.0.1:{port}/api/traces/{trace}",headers=headers(tenant))
    if reply.status_code==404:
        return []
    parse = tempo_spans if engine=="tempo" else jaeger_spans
    return sorted(parse(reply.raise_for_status().json()))
