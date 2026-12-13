"""Local pilot identity registry and server-side permissions."""

from dataclasses import dataclass
from hmac import compare_digest

from .profile import ROLES, SERVICES, digest

SHOP = frozenset(SERVICES) - {"reports"}
RIGHTS = {
    "producer": {"ingest"},
    "viewer": {"read"},
    "owner": {"read", "configure"},
    "operator": {"read", "transition", "request", "stop"},
    "approver": {"read", "approve", "reject", "stop"},
    "admin": {"read", "disable", "stop", "provision"},
    "standby": {"claim", "renew", "release"},
}


@dataclass(frozen=True)
class Principal:
    name: str
    role: str
    services: frozenset[str]
    organization: str = "pilot"
    environment: str = "lab"

    @property
    def scope(self):
        return f"{self.organization}/{self.environment}"


def identify(authorization, registry):
    if not authorization.startswith("Bearer ") or len(authorization) > 160:
        return None
    supplied = digest(authorization[7:])
    for name, expected in registry["credentials"].items():
        if not compare_digest(supplied, expected):
            continue
        service = name.removeprefix("source-")
        if name.startswith("source-") and service in SERVICES:
            return Principal(name, "producer", frozenset([service]))
        if name == "standby":
            return Principal(name, name, frozenset(["fulfilment"]))
        if name in ROLES:
            return Principal(name, "operator" if name == "operator2" else name,
                             frozenset(SERVICES) if name in ("admin", "viewer") else SHOP)
    return None


def authorize(actor, action, service=None, scope="pilot/lab"):
    return (actor is not None and actor.scope == scope and action in RIGHTS.get(actor.role, ())
            and (service is None or service in actor.services))
