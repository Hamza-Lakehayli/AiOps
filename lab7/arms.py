"""Counterfactual replica only. No imports of the shop's execution client."""

from bisect import bisect_left
from dataclasses import dataclass

from ops7.policy import DELAY,LIFETIME,LIMIT,SPACING
from ops7.rules import Condition
from ops7.verify_action import post_check
from ops7.windows import percentile
from .replay import detector_inputs,simulate,snapshots
from .workloads import END

ARMS = ("passive","shadow","reactive","fixed","feedback")


@dataclass
class Trial:
    arm: str
    run: object
    leases: list
    reason: str


def service(run,t):
    a = bisect_left(run.arrivals,t)
    complete = sum(f<t for f in run.finishes)
    calls = run.attempts[bisect_left(run.attempts,(t-60,)):bisect_left(run.attempts,(t,))]
    latency = percentile([duration for _,code,duration in calls if code==201])
    return dict(available=int(latency is not None and len(calls)>=50),
                error_rate=sum(code>=500 for _,code,_ in calls)/len(calls) if calls else 1,
                latency_ms=latency,pending=a-complete,completed=sum(t-60<=f<t for f in run.finishes))


def triggers(tape,run,arm,model,policy):
    if arm=="reactive":
        condition = Condition()
        for t,signals in detector_inputs(tape,run):
            if condition.update("fulfilment_delay",t,*signals["fulfilment_delay"])["state"]=="confirmed":
                yield t
        return
    from ops7.models import predict
    from .selection import Notifications
    rows = snapshots(tape,run)
    alerts = Notifications(policy)
    scores = predict(model,[row["features"] for row in rows],methods=[policy["method"]])
    for row,score in zip(rows,scores,strict=True):
        t = row["tick"]
        if alerts.emit(t,score,t):
            yield t


def safe(tape,run,t,feedback):
    if t>=END or tape.recipe.gap(t-5):
        return False
    current = service(run,t)
    if not (current["available"] and current["pending"] and current["latency_ms"]<=500
            and current["error_rate"]<=.01):
        return False
    if feedback:
        return all(current["pending"]>service(run,t-width)["pending"] for width in (60,300))
    return True


def apply(tape,run,arm,alert,previous):
    start = alert+DELAY
    if (not safe(tape,run,alert,arm=="feedback") or not safe(tape,run,start,arm=="feedback")
            or any(start-p["start"]<SPACING for p in previous)
            or sum(p["start"]>start-3600 for p in previous)>=LIMIT):
        return None
    end = min(start+LIFETIME,END)
    existing = [(p["start"],p["end"]) for p in previous]
    candidate = simulate(tape,[*existing,(start,end)])
    base = service(run,start)
    empty = 0
    reason = "expiry"
    for t in range(start+5,end,5):
        after = service(candidate,t)
        empty = empty+1 if after["pending"]==0 else 0
        outcome = post_check(base,after,t-start)
        if tape.recipe.gap(t-5) or outcome in ("worse","inconclusive","no_improvement"):
            end,reason = t,"stale" if tape.recipe.gap(t-5) else outcome
            break
        if arm=="feedback" and empty>=2:
            end,reason = t,"empty"
            break
    return dict(alert=alert,start=start,end=end,reason=reason,available=tape.recipe.reserve_available)


def run_arm(tape,arm,gate,model=None,policy=None):
    if arm not in ARMS:
        raise ValueError("Unknown strategy")
    run = simulate(tape)
    if arm in ("passive","shadow") or not gate.eligible:
        return Trial(arm,run,[],"not_eligible" if not gate.eligible else "observation")
    if not policy or policy["method"]!=gate.method or policy["threshold"]!=gate.threshold:
        raise ValueError("Wrong frozen detector")
    leases = []
    cursor = 0
    while cursor<END:
        for alert in triggers(tape,run,arm,model,policy):
            if alert<cursor:
                continue
            action = apply(tape,run,arm,alert,leases)
            if action:
                leases.append(action)
                cursor = action["end"]
                run = simulate(tape,[(a["start"],a["end"]) for a in leases])
                break
        else:
            break
    return Trial(arm,run,leases,"executed" if leases else "no_grant")
