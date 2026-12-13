"""Stateful, deterministic worker proposals. No actuator or references here."""

from dataclasses import dataclass
from typing import Literal

AGENT_VERSION = "reserve-feedback-v1"


@dataclass(frozen=True, slots=True)
class Observation:
    instance: str
    tick: int
    heartbeat: int | None
    status: str
    depth: int | None
    balance: int | None
    retries: int | None
    completions: int | None
    oldest: int | None
    idle_intervals: int | None

    def fresh(self):
        counts = (self.tick, self.heartbeat, self.depth, self.retries, self.completions, self.oldest, self.idle_intervals)
        return (self.status == "ready" and all(type(v) is int and v >= 0 for v in counts)
                and type(self.balance) is int and 0 < self.tick-self.heartbeat <= 90)

    @classmethod
    def from_row(cls, instance, row):
        features = row["features"] or {}
        return cls(instance, row["tick"], row["heartbeat"], row["data_status"],
                   *(features.get(k) for k in ("queue_depth", "balance_300", "retry_count_300",
                                               "completions_60", "oldest_wait_s", "zero_completion_intervals")))

    @property
    def pressure(self):
        return self.fresh() and self.depth > 0 and (self.balance > 0 or self.retries > 0)


@dataclass(frozen=True, slots=True)
class Alert:
    instance: str
    tick: int
    published: int
    expires: int
    policy_hash: str

    def valid(self, instance, now):
        return (self.instance == instance and self.tick <= self.published <= now < self.expires
                and now-self.tick <= 60 and self.expires == self.tick+600)


@dataclass(frozen=True, slots=True)
class Proposal:
    disposition: Literal["observe", "request_reserve", "release_reserve", "escalate_review"]
    reason: str
    evidence_id: str


class PreventionAgent:
    def __init__(self, instance):
        self.instance = instance
        self.last_tick = self.lease_start = None
        self.empty = 0
        self.escalated = False

    def propose(self, observation: Observation, alert: Alert | None, state: int | None):
        """State is the confirmed activation second or None. Never the primary service state."""
        obs = observation
        evidence = f"H{obs.heartbeat}" if obs.heartbeat is not None else "missing"
        if (obs.instance != self.instance or not obs.fresh() or
                (self.last_tick is not None and obs.tick <= self.last_tick)):
            return Proposal("observe", "abstain", evidence)
        if self.last_tick != obs.tick-60 or state != self.lease_start:
            self.empty = 0
        if state != self.lease_start:
            self.escalated = False
        self.last_tick, self.lease_start = obs.tick, state
        if state is not None:
            self.empty = self.empty + 1 if obs.depth == 0 and obs.heartbeat >= state else 0
            if self.empty >= 2:
                return Proposal("release_reserve", "two_empty_ticks", evidence)
            if not self.escalated and obs.heartbeat-state >= 120 and obs.idle_intervals >= 4:
                self.escalated = True
                return Proposal("escalate_review", "still_pending", evidence)
            return Proposal("observe", "lease_active", evidence)
        if not alert or not alert.valid(self.instance, obs.tick):
            return Proposal("observe", "no_fresh_alert", evidence)
        if obs.pressure:
            return Proposal("request_reserve", "backlog_pressure", evidence)
        return Proposal("observe", "no_pressure", evidence)
