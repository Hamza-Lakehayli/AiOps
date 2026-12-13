"""Single-writer, simulation-only authorization and reserve lease management."""

import json
import os
from pathlib import Path
from threading import RLock

from .prevention_agent import AGENT_VERSION, Alert, Observation, Proposal
from .prevention_selection import Notifications
from .prevention_validation import verified_policy
from .v6_evidence import fingerprint

DELAY = 30
LEASE = 300
SPACING = 600
LIMIT = 2
ARMS = ("passive", "shadow", "fixed", "feedback", "reactive")


class Authority:
    """Construct from verified local study files only, never from a request payload."""
    def __init__(self, fit, eligibility):
        evidence = verified_policy(Path(fit), Path(eligibility))
        self.policy = evidence["policy"]
        self.enabled = evidence["eligible"]
        self.identity = fingerprint([evidence["version"], evidence["fit"], self.policy, AGENT_VERSION])


class Controller:
    def __init__(self, authority, instance, ledger, *, arm="shadow"):
        if arm not in ARMS or not isinstance(authority, Authority):
            raise ValueError("Unknown lab arm or authority")
        self.arm, self.instance, self.authority = arm, instance, authority
        self.notifications = Notifications(authority.policy)
        self.active = self.pending = self.observation = self.alert = None
        self.starts = []
        self.scheduled = set()
        self.cancelled = False
        self.cost = 0
        self.events = []
        self._lock = RLock()
        # Never resume or truncate a prior execution, including a partial/corrupt journal.
        self._stream = Path(ledger).open("x", encoding="utf-8", newline="\n")

    def record(self, t, event, **fields):
        item = dict(t=t, event=event, instance=self.instance, arm=self.arm, version=AGENT_VERSION,
                    policy=self.authority.identity, **fields)
        self._stream.write(json.dumps(item, sort_keys=True, allow_nan=False) + "\n")
        self._stream.flush()
        if event == "scheduled":
            os.fsync(self._stream.fileno())
        self.events.append(item)

    def observe(self, row):
        """The only alert issuer. An arbitrary proposal cannot manufacture an alert."""
        obs = Observation.from_row(self.instance, row)
        if self.observation and obs.tick <= self.observation.tick:
            raise ValueError("Replayed or out-of-order decision")
        self.observation = obs
        self.alert = None
        if not obs.fresh():
            self.notifications.consecutive = 0
            return None
        if not self.authority.enabled or self.cancelled:
            return None
        if self.arm == "reactive":
            emitted = obs.depth > 0 and obs.idle_intervals >= 2
        else:
            emitted = self.notifications.emit(row)
        if emitted:
            self.alert = Alert(self.instance, obs.tick, obs.tick, obs.tick+600, self.authority.identity)
            self.record(obs.tick, "alert", evidence=f"H{obs.heartbeat}")
        return self.alert

    def deny_reason(self, t, alert):
        if self.cancelled:
            return "cancelled"
        if self.arm in ("passive", "shadow") or not self.authority.enabled:
            return "observation_only"
        if (not alert or alert is not self.alert or alert.policy_hash != self.authority.identity
                or not alert.valid(self.instance, t)):
            return "invalid_alert"
        if not self.observation.fresh() or t-self.observation.heartbeat > 90:
            return "stale"
        if not self.observation.depth:
            return "cleared"
        if self.pending or self.active is not None:
            return "overlap"
        if len(self.starts) >= LIMIT:
            return "limit"
        if self.starts and t + DELAY - self.starts[-1] < SPACING:
            return "spacing"
        return None

    def authorize(self, t, proposal, alert):
        with self._lock:
            if self.cancelled:
                return "cancelled"
            if type(proposal) is not Proposal or proposal.disposition not in {
                "observe", "request_reserve", "release_reserve", "escalate_review"
            }:
                self.record(t, "rejected", reason="invalid_proposal")
                return "invalid_proposal"
            if proposal.disposition == "observe":
                return "observe"
            allowed = {"request_reserve": {"backlog_pressure", "fixed_alert", "reactive_idle"},
                       "release_reserve": {"two_empty_ticks"}, "escalate_review": {"still_pending"}}
            if proposal.reason not in allowed[proposal.disposition]:
                self.record(t, "rejected", reason="unknown_reason")
                return "unknown_reason"
            if not self.observation or proposal.evidence_id != f"H{self.observation.heartbeat}":
                self.record(t, "rejected", reason="unknown_evidence")
                return "unknown_evidence"
            self.record(t, "proposed", action=proposal.disposition, evidence=proposal.evidence_id, reason=proposal.reason)
            if proposal.disposition == "release_reserve":
                self.release(t, "early_release")
                return "released"
            if proposal.disposition == "escalate_review":
                self.record(t, "review")
                return "review"
            reason = self.deny_reason(t, alert)
            if self.arm == "feedback" and not self.observation.pressure:
                reason = reason or "no_pressure"
            if reason:
                self.record(t, "rejected", reason=reason)
                return reason
            key = fingerprint([self.instance, self.arm, alert.tick, proposal.disposition])
            if key in self.scheduled:
                self.record(t, "rejected", reason="duplicate")
                return "duplicate"
            self.record(t, "scheduled", key=key, tick=alert.tick, due=t+DELAY)
            self.scheduled.add(key)
            self.pending = (t+DELAY, alert)
            return "scheduled"

    def release(self, t, reason):
        start, self.active, self.pending = self.active, None, None
        if start is not None:
            self.record(t, "released", reason=reason, started=start, reserve_seconds=t-start)
            self.record(t, "post_check", outcome="inconclusive" if not self.observation or
                        not self.observation.fresh() or self.observation.heartbeat < start or
                        t-self.observation.heartbeat > 90 or not self.observation.completions
                        else "completion_observed")

    def advance(self, t, latest, available):
        """Run before second t. `latest` is a heartbeat already received strictly before t."""
        with self._lock:
            if self.cancelled:
                return False
            fresh = (latest and 0 < t-latest["event_time"] <= 90 and latest["ingested_at"] <= t
                     and latest["run_id"] == self.instance)
            if self.active is not None:
                if t >= self.active+LEASE:
                    self.release(t, "expired")
                elif not fresh:
                    self.release(t, "stale")
            if self.pending and t >= self.pending[0]:
                due, alert = self.pending
                self.pending = None
                reason = self.deny_reason(t, alert)
                if not fresh or not latest["queue_depth"] or t != due:
                    reason = reason or "stale_or_cleared"
                if reason:
                    self.record(t, "rejected", reason=reason)
                else:
                    self.starts.append(t)
                    self.active = t
                    self.record(t, "activated", alert_tick=alert.tick, expires=t+LEASE, available=available)
            if self.active is not None:
                self.cost += 1
                return True
            return False

    def close(self, t, interrupted=False):
        with self._lock:
            self.cancelled = True
            try:
                self.release(t, "interrupted" if interrupted else "shutdown")
                self.record(t, "interrupted" if interrupted else "closed", reserve_seconds=self.cost)
            finally:
                self._stream.close()
