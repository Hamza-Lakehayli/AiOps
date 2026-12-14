"""Read-only summaries: distinguish decisions, estimated times and model scores."""

from ops84.policy import FIELDS
from .agent import covered


def breaches(report, service):
    return [{k:entry.get(k) for k in ("metric","observed","threshold","comparator","count")}
            for entry in report.get("evidence",{}).values()
            if entry["service"]==service and entry["breach"]]


def baseline(app, service, cutoff):
    """Only the preceding completed minute is comparable. Never consult later reviews."""
    for item in app.recent:
        w = item["window"]
        if w["service"]!=service or w["end"]>cutoff:
            continue
        if cutoff-w["end"]>=60 or w["exclusions"]:
            return None
        comparison = item["comparison"]
        return dict(at=w["end"],support=comparison["support"],bands=[
            dict(field=k,value=w["values"][k],upper=b["upper"],median=b["median"])
            for k,b in comparison["bands"].items() if k in w["values"]])
    return None


def first_signal(app, service, at, received, reason, report, forecasts, limit):
    """Take a point-in-time copy before a forecast is closed by the next sample."""
    scope = app.key if app else "host"
    if app:
        rules = {(FIELDS[b["metric"]],b["threshold"],b["comparator"]) for b in breaches(report,service)
                 if b["metric"] not in ("latency_p95","error_rate")}
    else:
        rules = {(service,report["threshold"],">=")}
    projections = []
    for f in forecasts:
        if (f["app"]==scope and f["service"]==(service if app else "machine")
                and (f["field"],f["threshold"],f.get("comparator",">=")) in rules and f["published"]<=at
                and 0<at-f["at"]<=10 and 0<=received-f["at"]<=10):
            projections.append({k:f[k] for k in ("at","field","value","threshold","eta_s","band","comparator") if k in f})
    return dict(at=at,received=received,reason=reason,required=limit,projections=projections,
                baseline=baseline(app,service,at) if app else None)


def incident_summary(item):
    report = item["evidence"]
    if item["app"]=="host":
        rules = [dict(metric=item["service"],observed=report["observed"],threshold=report["threshold"],
                      comparator=">=",count=1)]
    else:
        rules = breaches(report,item["service"])
    probe_error = item["reason"] if item["reason"] in ("Connexion impossible","Délai de connexion dépassé") else None
    return dict(rules=rules,probe_error=probe_error,code=next((s["code"] for s in report.get("signatures",[])
                                     if s["service"]==item["service"]),None),
                status=report.get("latest_fields",{}).get("status"))


def breached(value,threshold,comparator):
    if comparator not in (">",">="):
        raise ValueError("Unsupported forecast comparator")
    return value>threshold if comparator==">" else value>=threshold


def outlook(app,service,field,threshold,values,now,risk,comparator=">="):
    """Expose why the trend did or did not emit without synthesizing a probability."""
    current = values[-1] if values else (None,None)
    if risk:
        state = risk["band"]
    elif not values:
        state = "waiting"
    elif now-current[0]>10:
        state = "stale"
    elif breached(current[1],threshold,comparator):
        state = "reached"
    elif not covered(values,now):
        state = "insufficient"
    else:
        state = "no_crossing"
    return dict(app=app,service=service,field=field,threshold=threshold,comparator=comparator,at=current[0],value=current[1],
                state=state,eta_s=risk["eta_s"] if risk else None,samples=len(values))


def model_rows(legacy, policy, candidate, selected):
    """Present native units. Decision margins and anomaly indices are not probabilities."""
    rows = []
    for key in ("logistic","boosting","drain","isolation","mad"):
        rule = policy.get("eligible",{}).get(key) or policy.get("diagnostic",{}).get(key,{})
        unit = "seconds" if key=="drain" else "index" if key in ("isolation","mad") else "margin"
        rows.append(dict(model="v7_"+key,value=legacy.get(key),unit=unit,
                         probability=legacy.get("probabilities",{}).get(key),
                         threshold=rule.get("threshold"),persistence=rule.get("persistence")))
    method = selected.get("method")
    for key in ("boosting","trend"):
        calibrated = candidate.get("probability") if key=="boosting" else None
        threshold = selected.get("threshold") if method==key or (key=="boosting" and method=="probability") else None
        rows.append(dict(model="v75_"+key,value=candidate.get(key),unit="seconds" if key=="trend" else "margin",
                         probability=calibrated,threshold=threshold,probability_threshold=method=="probability" and key=="boosting",
                         persistence=selected.get("persistence") if threshold is not None else None))
    return rows
