"""Read-only view of retained HTTP observations, separate from probe health."""

from ops932.operations import alias


def inventory(policy):
    return {(e["node"],e["operation"]):e for e in policy["endpoints"]}


def coverage(app,cases,now):
    declared = inventory(app.policy)
    observations = {}
    unattributed = excluded = 0
    for point in app.samples:
        if point.get("probe_failed") is not None or point["at"]>now:
            continue
        recent = now-point["at"]<=60
        if point.get("excluded"):
            excluded += recent
            continue
        key = point["service"],point.get("operation")
        if key not in declared:
            unattributed += recent and "status" in point
            continue
        info = observations.setdefault(key,dict(count=0,latest=None,complete=0))
        info["count"] += recent
        needs_time = (point["service"],"timeout") in app.learner.base.rules
        if recent and "status" in point and (not needs_time or "duration_ms" in point):
            info["complete"] += 1
        if not info["latest"] or point["at"]>=info["latest"]["at"]:
            info["latest"] = point

    active = {c["operation_id"]:c["id"] for c in cases if c["app"]==app.key and
              c.get("operation_id") and c["resolved"] is None}
    rows = []
    for (service,name),endpoint in declared.items():
        uid = alias(app.learner.base.ref,service,name)
        rule = app.learner.base.rules.get((service,"timeout"))
        info = observations.get((service,name),{})
        last = info.get("latest") or {}
        version = app.policy["nodes"][service]["version"]
        if not version:
            state = "unbound"
        elif not last:
            state = "missing"
        elif not info["count"]:
            state = "stale"
        elif "status" not in last or (rule and "duration_ms" not in last):
            state = "partial"
        elif info["complete"]<2:
            state = "sparse"
        else:
            state = "observed"
        rows.append(dict(service=service,operation=name,operation_id=uid,version=version,
                         critical=endpoint.get("critical",False),incident=active.get(uid),
                         timeout_ms=rule["threshold"] if rule else None,state=state,
                         count=info.get("count",0),complete=info.get("complete",0),
                         at=last.get("at"),status=last.get("status"),duration_ms=last.get("duration_ms")))
    rows.sort(key=lambda r:(not r["critical"],not r["incident"],r["state"]=="observed",r["service"],r["operation"]))
    probe = None
    if app.config["url"]:
        last = app.last.get("http")
        probe = dict(state=last["state"],at=last["at"]) if last else dict(state="waiting")
    elif app.policy.get("health_probe"):
        probe = dict(getattr(app,"health",dict(state="waiting")))
    if probe and "at" in probe and not 0<=now-probe["at"]<=10:
        probe["state"] = "stale"
    return dict(at=now,contract=app.learner.base.ref,operations=rows,probe=probe,unattributed=unattributed,
                excluded=excluded,buffer_full=len(app.samples)==app.samples.maxlen,authority=False)
