"""Strict, bounded public contract. Never store an unvalidated request body."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .identity import authorize

MAX_BYTES = 256 * 1024
Service = Literal["gateway", "orders", "payments", "fulfilment", "reports"]
HexID = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
Value = Annotated[float, Field(ge=0, le=1e12, allow_inf_nan=False)]
UNITS = {
    "queue_depth": "jobs", "oldest_age": "seconds", "arrivals": "jobs", "completions": "jobs",
    "slots": "workers", "retries": "events", "heartbeat": "count", "pool_usage": "ratio",
    "cpu": "ratio", "memory": "bytes", "disk": "bytes",
}
OPERATIONS = {
    "gateway": {"checkout", "catalog", "session"}, "orders": {"submit", "status"},
    "payments": {"authorize"}, "fulfilment": {"process"}, "reports": {"render"},
}
INSTANCES = {
    "gateway": "gateway-a", "orders": "orders-a", "payments": "payments-a",
    "fulfilment": "worker-a", "reports": "renderer-a",
}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Log(Strict):
    level: Literal["info", "warning", "error"]
    code: Literal["started", "succeeded", "failed", "retry", "gap", "unavailable"]


class Metric(Strict):
    name: str = Field(max_length=32)
    value: Value
    unit: str = Field(max_length=16)
    interval_s: int = Field(ge=1, le=900)

    @model_validator(mode="after")
    def registered(self):
        if UNITS.get(self.name) != self.unit or (self.unit == "ratio" and self.value > 1):
            raise ValueError("Unknown metric or invalid unit")
        if self.unit not in ("ratio", "seconds") and not self.value.is_integer():
            raise ValueError("Expected whole count")
        return self


class Span(Strict):
    trace_id: HexID
    span_id: HexID
    parent_id: HexID | None
    dependency: Service
    duration_ms: Value
    result: Literal["ok", "error", "timeout", "declined"]


class Change(Strict):
    version: str = Field(pattern=r"^v[0-9]{1,5}(\.[0-9]{1,5}){0,2}$")
    resource: Literal["deployment", "configuration"]


class Business(Strict):
    transaction_ref: HexID
    stage: Literal["checkout", "accepted", "completed", "rendered"]
    result: Literal["ok", "error", "timeout", "declined"]
    elapsed_ms: Value


KINDS = {"log": Log, "metric": Metric, "span": Span, "change": Change, "business": Business}


class Event(Strict):
    id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
    service: Service
    instance: str = Field(max_length=32)
    at: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,6})?Z$")
    kind: Literal["log", "metric", "span", "change", "business"]
    operation: str = Field(max_length=32)
    data: Log | Metric | Span | Change | Business

    @property
    def timestamp(self):
        return datetime.fromisoformat(self.at).timestamp()

    @model_validator(mode="after")
    def registered(self):
        if self.instance != INSTANCES[self.service] or self.operation not in OPERATIONS[self.service]:
            raise ValueError("Unknown instance or operation")
        if not isinstance(self.data, KINDS[self.kind]) or self.timestamp < 0:
            raise ValueError("Invalid signal")
        return self


class Batch(Strict):
    version: int = Field(alias="schema", ge=1, le=1)
    events: list[Event] = Field(min_length=1, max_length=100)

    def check(self, actor, received):
        if any(not authorize(actor, "ingest", e.service) for e in self.events):
            raise PermissionError("Wrong scope")
        if any(e.timestamp > received+5 for e in self.events):
            raise ValueError("Clock skew")
