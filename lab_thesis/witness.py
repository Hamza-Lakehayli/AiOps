"""Supervisor-owned trial observations, independent of the detector."""

from dataclasses import dataclass,field
from datetime import datetime,timezone
from hashlib import sha256
import hmac
from math import isfinite
from random import Random
from secrets import token_hex
from time import monotonic

from shop.common import canonical


@dataclass(frozen=True)
class Offer:
    key: str
    at: float
    sku: str
    quantity: int

    def body(self):
        return dict(key=self.key,sku=self.sku,quantity=self.quantity,token="accept")

    def digest(self):
        return sha256(canonical(self.body())).hexdigest()


def schedule(seed,times):
    rng = Random(seed)
    return tuple(Offer(f"order-{seed}-{n}",at,rng.choice(("mouse","keyboard","notebook")),rng.randint(1,4))
                 for n,at in enumerate(times))


@dataclass(frozen=True)
class Run:
    offers: tuple
    uid: str = field(default_factory=lambda:token_hex(16))
    origin: float = field(default_factory=monotonic)
    utc: str = field(default_factory=lambda:datetime.now(timezone.utc).isoformat())

    def elapsed(self):
        return monotonic()-self.origin


def receipt(row,secret):
    expected = hmac.digest(secret.encode(),canonical(row["receipt"]),"sha256").hex()
    if not hmac.compare_digest(expected,row["tag"]):
        raise ValueError("invalid signature")
    return row["receipt"]


def inspect_arm(run,arm,secret,*,interrupted=False):
    """Client attempt times are relative; signed shop times use the arm's UTC origin."""
    offers = {o.key:o for o in run.offers}
    if (not offers or len(offers)!=len(run.offers) or arm["run"]!=run.uid or not arm["identity"]
            or arm["operator_stop"]!=interrupted or arm["restart_count"] or arm["identity"]!=arm["final_identity"]):
        raise ValueError("invalid run or process continuity")
    end = arm["observed_until"]
    if not isfinite(end) or not 0<end<=240:
        raise ValueError("invalid clock")
    responses = arm["responses"]
    if [r["key"] for r in responses]!=list(offers):
        raise ValueError("missing, repeated or reordered offer")
    counts = dict(offered=len(offers),attempted=len(responses),accepted=0,rejected=0,failed=0,
                  completed=0,late=0,duplicates=0)
    accepted = {}
    previous = 0
    for r in responses:
        o = offers[r["key"]]
        if (r["digest"]!=o.digest() or not previous<=o.at<=r["sent"]<=r["at"]<=end
                or r["sent"]-o.at>.5):
            raise ValueError("different offer or invalid elapsed time")
        previous = o.at
        if r["status"]==201:
            if not r["order_id"] or r["order_id"] in accepted:
                raise ValueError("invalid acceptance")
            accepted[r["order_id"]] = r
            counts["accepted"] += 1
        else:
            counts["rejected" if 400<=r["status"]<500 else "failed"] += 1
    times,done = {},{}
    for index,signed in enumerate(arm["receipts"],1):
        item = receipt(signed,secret)
        key = item["request_key"]
        response = accepted.get(item["order_id"])
        at = item["at"]-arm["utc_origin"]
        if (not response or response["key"]!=key or item["seq"]!=index
                or not response["sent"]<=at<=end):
            raise ValueError("unmatched receipt")
        if item["stage"]=="accepted" and key not in times and at<=response["at"]:
            times[key] = at
        elif item["stage"]=="completed" and key in times and key not in done and at>=times[key]:
            if arm["outputs"].get(key)!=offers[key].digest():
                raise ValueError("incorrect output")
            done[key] = at
            counts["late"] += at-times[key]>90
        else:
            raise ValueError("duplicate or unordered receipt")
    counts["completed"] = len(done)
    if len(times)!=len(accepted):
        raise ValueError("missing acceptance receipt")
    if done.keys()!=arm["outputs"].keys():
        raise ValueError("report without completion receipt")
    exit_at = arm["exit_at"]
    failure = None
    if exit_at is not None:
        if (not 0<exit_at<=end or not interrupted and not arm["exit_code"] or not arm["lost_progress"]
                or any(t>exit_at for t in done.values()) or not any(t<=exit_at for t in times.values())):
            raise ValueError("uncorroborated process failure")
        failure = "interruption" if interrupted else "memory" if arm["oom"] else "scratch" if arm["enospc"] else "unclassified"
    elif len(done)!=len(accepted) or arm["lost_progress"] or arm["exit_code"] is not None:
        raise ValueError("missing completion or inconsistent liveness")
    return dict(**counts,failure=failure,exit_at=exit_at,completed_at=max(done.values(),default=None))


def verdict(run,control,protected,keys,family):
    a,b = (inspect_arm(run,arm,key) for arm,key in zip((control,protected),keys,strict=True))
    if control["identity"]==protected["identity"] or control.get("action"):
        raise ValueError("invalid control")
    if b["failure"]:
        return "failed"
    if not a["failure"]:
        return "inconclusive"
    action = protected.get("action")
    if (not action or action.get("cancelled") or family not in ("memory","scratch") or a["failure"]!=family
            or action["run"]!=run.uid or action["identity"]!=protected["identity"] or action["family"]!=family
            or action.get("effective") is None
            or not 0<=action["warning"]<action["requested"]<=action["effective"]<a["exit_at"]
            or not action["relief"] or not action["restored"] or b["completed"]!=b["offered"]
            or b["completed_at"]<=a["exit_at"] or protected["observed_until"]-b["completed_at"]<60):
        return "unproven"
    if "frames" in protected:
        if any(f.get("action") for f in control["frames"]):
            raise ValueError("unexpected action in control")
        active = [f for f in protected["frames"] if f.get("action")==action["id"] and f["streaming"]
                  and action["requested"]<=f["elapsed"] and 0<=f["elapsed"]-f["measured"]<=5]
        initial = [f for f in protected["frames"] if f["elapsed"]<=action["requested"]]
        if not active or not initial or active[0]["elapsed"]>=a["exit_at"]:
            return "unproven"
        base = initial[-1]
        if (action["requested"]-base["measured"]>5 or not base[family+"_limit"]
                or not 0.5<=base[family]/base[family+"_limit"]<.9):
            return "unproven"
        plateau = None
        relief = False
        for f in active:
            if f[family+"_limit"]!=base[family+"_limit"]:
                return "unproven"
            if f[family]<.9*base[family+"_limit"] and f["completed"]>base["completed"]:
                if plateau is None:
                    plateau = f
                if (f[family]<=.8*base[family] or
                        f["elapsed"]-plateau["elapsed"]>=30 and f["completed"]>plateau["completed"]):
                    relief = True
            else:
                plateau = None
        last = protected["frames"][-1]
        if (not relief or not last.get("restored") or last["streaming"] or last.get("reserve")
                or last["elapsed"]-last["measured"]>5):
            return "unproven"
    return "prevented"
