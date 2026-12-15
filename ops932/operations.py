"""Declared HTTP operations only. Never infer a template from a request URL."""

from ops84.extract import fingerprint


def resolve(policy,service,method,route):
    if not isinstance(method,str) or not isinstance(route,str) or len(method)>10 or len(route)>256:
        return None
    name = method.upper()+" "+route
    if any(e["node"]==service and e["operation"]==name for e in policy["endpoints"]):
        return name
    return None


def alias(contract,service,name):
    return fingerprint([contract,service,name])


def lookup(policy,data):
    uid = data.get("operation_id")
    if uid is None:
        return None
    for e in policy["endpoints"]:
        if e["node"]==data["service"] and alias(data["contract"],e["node"],e["operation"])==uid:
            return e["operation"]
    raise ValueError("unknown_operation")


def scope(item):
    return identity(item["app"],item["service"],item.get("operation_id"))


def identity(app,service,uid):
    return app,(service,uid) if uid else service


def observe(monitor,app,data,name,report,log,span):
    """Only request-level evidence can confirm or clear an operation symptom."""
    service = data["service"]
    uid = data["operation_id"]
    fields = data["fields"]
    status = fields.get("status")
    at = data["at"]
    key = identity(app.key,service,uid)
    last = monitor.streaks.get(key)
    active = monitor.active.get(key)
    if (last and at<last[1]) or (active and at<active["confirmed_at"]):
        return
    rule = app.learner.base.rules.get((service,"timeout"))
    duration = fields.get("duration_ms")
    slow = rule and duration is not None and duration>=rule["threshold"]
    failed = status is not None and status>=500
    healthy = status is not None and 200<=status<300 and (not rule or duration is not None)
    reason = f"HTTP {status}" if failed else "timeout" if slow else None
    evidence = {}
    hypotheses = []
    if rule and duration is not None:
        ref = fingerprint([uid,report["trigger"],"timeout"])
        evidence[ref] = dict(service=service,metric="timeout",observed=duration,count=1,
            threshold=rule["threshold"],comparator=rule["breach"],breach=bool(slow),
            first=at,last=at,documents=rule["refs"])
        hypotheses.append(dict(service=service,cause="timeout",support=[ref] if slow else [],
                               against=[] if slow else [ref],missing=[]))
    snapshot = dict(report,operation=name,operation_id=uid,evidence=evidence,hypotheses=hypotheses,
                    signatures=[],missing={},latest_fields={k:fields[k] for k in ("duration_ms","status") if k in fields},
                    possible_mechanism=None,location=service,status="symptom" if reason else
                    "within_observed_limits" if healthy else "unknown")
    monitor.detect(app.key,service,True if reason else False if healthy else None,
                   reason,snapshot,log,span=span,measured_at=at)
