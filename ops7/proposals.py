"""Deterministic, read-only recommendations for the registered lab queue."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Proposal:
    disposition: str
    reason: str
    evidence: tuple = ()


def healthy(snapshot):
    limits = {"payment_p95":500,"checkout_errors":.01,"pool_usage":.7}
    return all(type(snapshot.get(k)) in (int,float) and isfinite(snapshot[k]) and
               0<=snapshot[k]<=limit for k,limit in limits.items()) and snapshot["pool_usage"]<.7


def propose(snapshot):
    if not snapshot:
        return Proposal("observe","no_evidence")
    analysis = snapshot.get("analysis",{})
    refs = tuple(analysis.get("support",()))
    if not healthy(snapshot):
        return Proposal("escalate_review","dependency_veto",refs)
    if analysis.get("cause")!="local_capacity" or analysis.get("contradictions"):
        return Proposal("observe","uncertain_cause",refs)
    if not (snapshot.get("forecast") or {}).get("warning"):
        return Proposal("observe","no_authorized_forecast",refs)
    if not refs or not snapshot.get("depth"):
        return Proposal("observe","no_backlog",refs)
    return Proposal("request_reserve","local_capacity",refs)
