"""Shadow persistence and direct wait evidence; never manufacture a missing signal."""

from ops84.extract import fingerprint


def persistence(current, previous):
    window = current["window"]
    compare = current["comparison"]
    fields = []
    if previous:
        old = previous["window"]
        if (not window["exclusions"] and not old["exclusions"] and window["group"] == old["group"]
                and old["end"] == window["start"] and compare["ready"] and previous["comparison"]["ready"]):
            fields = sorted(set(compare["deviations"]).intersection(previous["comparison"]["deviations"]))
    return dict(persistent=fields, novelty=any(compare["novelty"].values()),
                advisory=bool(fields), authority=False)


def validate_wait(policy, service, wait, duration):
    if wait is None:
        return
    if (service not in policy.get("lock_checks", {}) or type(wait) not in (int,float)
            or type(duration) not in (int,float) or not 0 <= wait <= duration <= 3600000):
        raise ValueError("Attente SQL non déclarée ou hors de la requête")


def diagnose(policy, event, report, wait):
    """Only a simultaneous slow request and measured relation wait support contention."""
    service = event["service"]
    rule = policy.get("lock_checks", {}).get(service)
    if not rule:
        return None
    duration = event.get("duration_ms")
    validate_wait(policy, service, wait, duration)
    limit = next((c for c in policy["checks"] if c["service"] == service and c["metric"] == "timeout"), None)
    slow = limit is not None and duration is not None and duration >= limit["threshold"]
    evidence = "missing" if wait is None else "observed" if wait >= rule["threshold_ms"] else "below_limit"
    return dict(service=service, duration_ms=duration, lock_wait_ms=wait, limit_ms=rule["threshold_ms"],
                state=evidence, mechanism="relation_lock" if slow and evidence == "observed" else None,
                reference=fingerprint([report["trigger"], rule["ref"], duration, wait]),
                document=rule["ref"], underlying_trigger="unverified", authority=False)
