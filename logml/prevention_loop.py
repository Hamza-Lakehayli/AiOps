"""Causal single-arm execution. References are joined only after shutdown."""

from dataclasses import dataclass
from time import perf_counter

from .prevention_agent import PreventionAgent, Proposal
from .prevention_detector import WorkerDetector
from .prevention_policy import Controller
from .prevention_sim import WorkerState


@dataclass
class Trial:
    arm: str
    digest: str
    state: WorkerState
    events: list
    frames: list
    seconds: float


def run_arm(tape, arm, authority, fitted, journal, cancelled=lambda: False):
    start = perf_counter()
    digest = tape.digest
    token = digest[:20]
    state = WorkerState(token)
    agent = PreventionAgent(token)
    method = authority.policy["method"]
    detector = WorkerDetector(fitted, method)
    controller = Controller(authority, token, journal, arm=arm)
    frames = []
    complete = False
    t = 0
    try:
        for t in range(len(tape.service)):
            if cancelled():
                raise InterruptedError("Cancelled simulation")
            latest = state.logs[-1] if state.logs else None
            reserve = controller.advance(t, latest, tape.reserve_available)
            state.step(tape, t, reserve)
            if t % 60:
                continue
            row = detector.observe(state.logs, t)
            alert = controller.observe(row)
            observation = controller.observation
            if arm in ("feedback", "shadow"):
                proposal = agent.propose(observation, alert, controller.active)
            elif alert and arm in ("fixed", "reactive"):
                proposal = Proposal("request_reserve", "fixed_alert" if arm == "fixed" else "reactive_idle",
                                    f"H{observation.heartbeat}")
            else:
                proposal = Proposal("observe", "passive" if arm == "passive" else "no_fresh_alert", "missing")
            result = controller.authorize(t, proposal, alert)
            frames.append(dict(t=t, pending=len(state.queue), completed=len(state.completions),
                               score=row["scores"].get(method), status=row["data_status"], alert=bool(alert),
                               proposal=proposal.disposition, reason=proposal.reason, evidence=proposal.evidence_id,
                               decision=result, active=controller.active, cost=controller.cost))
        complete = True
    finally:
        controller.close(t+1 if complete else t, interrupted=not complete)
    return Trial(arm, digest, state, controller.events, frames, perf_counter()-start)
