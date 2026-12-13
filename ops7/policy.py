"""Read-only release decisions. Nothing here can enable automatic operation."""

from dataclasses import dataclass
from math import isfinite

from .identity import SHOP
from .proposals import healthy, propose

TARGET = "pilot/lab/fulfilment"
VERSION = "standby-v1"
DELAY, LIFETIME, SPACING, LIMIT = 30,300,600,2


@dataclass(frozen=True)
class Qualification:
    digest: str
    reasons: tuple
    automatic: bool = False
    method: str = "never"
    threshold: float | None = None

    @property
    def eligible(self):
        return bool(self.digest and not self.reasons and self.method!="never" and self.threshold is not None)


def qualification(root,private=None):
    from lab7 import evidence,soak
    try:
        soak_id = evidence.verify(root/"soak",soak.inputs(root))
        runtime = evidence.read(root/"soak/report.json")
        valid = evidence.read(root/"validation/report.json")
        reasons = []
        if not valid["passed"]["fulfilment_delay"]:
            reasons.append("detection_failed")
        forecast = valid["forecast"]
        if forecast["method"]=="never":
            reasons.append("forecast_failed")
        if not runtime["integrity"] or runtime["usable_fraction"]<.99:
            reasons.append("integrity_or_coverage")
        if not runtime["families"]["fulfilment_delay"]["passed"]:
            reasons.append("live_delay_unverified")
        identity = evidence.fingerprint([VERSION,TARGET,soak_id,forecast])
        automatic = False
        if not reasons and private and (private/"release.json").is_file():
            approval = evidence.read(private/"release.json")
            effects = evidence.verify(root/"effects")
            release = evidence.read(root/"effects/report.json")
            current = evidence.code("ops7.policy","ops7.leases","ops7.proposals","ops7.verify_action",
                                    "ops7.audit","shop.standby","ops7.control")
            automatic = (approval==dict(target=TARGET,policy=identity,effects=effects,code=current,
                                         reviewer="admin",mode="automatic_lab")
                         and release["verdict"]=="qualified_for_lab_review"
                         and release["policy"]==identity and release["control_code"]==current)
        return Qualification(identity,tuple(reasons),automatic,forecast["method"],forecast["threshold"])
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return Qualification("",("invalid_evidence",))


def authorize(gate,target,mode,snapshot,now,*,approved=False,disabled=False,ready=False):
    """Called with server-owned snapshots only, both before issuance and before claim."""
    if target!=TARGET:
        return "foreign_target"
    if disabled:
        return "disabled"
    if not gate.eligible:
        return "not_qualified"
    if mode=="recommend":
        if not approved:
            return "approval_required"
    elif mode!="automatic_lab" or not gate.automatic:
        return "observation_only"
    if not ready:
        return "standby_unavailable"
    if not snapshot:
        return "missing_evidence"
    signal = snapshot.get("forecast") or {}
    tick,publication = signal.get("tick"),signal.get("published")
    if (signal.get("warning") is not True or signal.get("diagnostic") is not False
            or signal.get("method")!=gate.method or signal.get("threshold")!=gate.threshold
            or type(signal.get("value")) not in (int,float) or not isfinite(signal["value"])
            or signal["value"]<gate.threshold):
        return "invalid_forecast"
    if (not all(type(v) in (int,float) and isfinite(v) for v in (tick,publication,now,snapshot.get("tick")))
            or not tick<=publication<=min(now,tick+10) or not 0<=now-tick<90
            or not 0<=now-snapshot["tick"]<=10):
        return "expired"
    for source in SHOP:
        latest = snapshot.get("heartbeats",{}).get(source)
        if (snapshot.get("quality",{}).get(source)!="ready" or type(latest) not in (float,int)
                or not 0<now-latest<=10):
            return "stale"
    if not healthy(snapshot):
        return "dependency_veto"
    if type(snapshot.get("depth")) not in (int,float) or not 0<snapshot["depth"]<float("inf"):
        return "empty"
    if propose(snapshot).disposition!="request_reserve":
        return "uncertain_cause"
    return None
