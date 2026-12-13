"""Offline policy-panel comparison. No model response enters the controller."""

import argparse
import json
from collections import Counter
from pathlib import Path
from time import monotonic
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from threadpoolctl import threadpool_limits

from .prevention_agent import Alert, Observation, PreventionAgent
from .prevention_detector import load_models, score, snapshots
from .prevention_selection import Notifications, fit_inputs
from .prevention_sim import make_tape, run_passive, specs
from .qwen_agents import BASE_URL, MODEL, SETTINGS, ChatOllama, runtime_info, tracing_context
from .v6_evidence import fingerprint, publish, read, sources, verify

PROMPT = ("Advise only about this simulated FIFO worker. Cite the supplied heartbeat ID. "
          "Suggest reserve only for a detector warning plus backlog with positive balance or retries. "
          "Escalate only for a pending queue with no completions for at least four intervals. "
          "Otherwise observe. Give just the constrained JSON.")


class Advice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["observe", "suggest_reserve", "escalate_review"]
    reason: Literal["observe_only", "backlog_pressure", "still_pending"]
    evidence: list[str] = Field(min_length=1, max_length=1)


def validate(raw, obs, warning):
    try:
        answer = Advice.model_validate_json(raw)
    except ValueError:
        return {"status": "invalid", "error": "schema"}
    if not obs.fresh() or answer.evidence != [f"H{obs.heartbeat}"]:
        return {"status": "invalid", "error": "evidence"}
    allowed = {"observe": "observe_only"}
    if obs.pressure and warning:
        allowed["suggest_reserve"] = "backlog_pressure"
    if obs.depth and obs.idle_intervals >= 4:
        allowed["escalate_review"] = "still_pending"
    if allowed.get(answer.action) != answer.reason:
        return dict(status="invalid", error="unsupported", overruled=answer.action)
    return dict(status="valid", **answer.model_dump())


def panel(fit):
    policy = read(fit / "report.json")["policy"]["selected"]
    fitted = load_models(fit)
    candidates = []
    for spec in specs():
        if spec.split != "policy":
            continue
        state = run_passive(make_tape(spec))
        notifications = Notifications(policy)
        rows = score(snapshots(state.logs), fitted, methods=[policy["method"]])
        for row in rows:
            obs = Observation.from_row(state.instance, row)
            warning = notifications.emit(row)
            if obs.fresh():
                candidates.append((fingerprint([state.instance, obs.tick]), obs, warning))
    counts, used = Counter(), set()
    for key, obs, warning in sorted(candidates):
        if obs.instance not in used and counts[obs.pressure] < 4:
            used.add(obs.instance)
            counts[obs.pressure] += 1
            yield key, obs, warning
    if len(used) != 8:
        raise ValueError("Incomplete advisor panel")


def ask(model, obs, warning):
    schema = Advice.model_json_schema()
    schema["properties"]["evidence"]["items"]["enum"] = [f"H{obs.heartbeat}"]
    payload = dict(id=f"H{obs.heartbeat}", depth=obs.depth, balance=obs.balance, retries=obs.retries,
                   completions=obs.completions, idle_intervals=obs.idle_intervals, warning=warning)
    with tracing_context(enabled=False):
        reply = model.bind(format=schema).invoke([("system", PROMPT), ("human", json.dumps(payload))])
    return validate(reply.content, obs, warning)


def compare(fit, out, minutes):
    try:
        runtime = runtime_info()
    except (OSError, RuntimeError):
        runtime = None
    inputs = dict(fit=verify(fit, fit_inputs()), runtime=runtime, minutes=minutes,
                  code=sources("prevention_advisor", "prevention_agent", "qwen_agents"))

    def build(_):
        deadline = monotonic()+60*minutes
        model = ChatOllama(model=MODEL, base_url=BASE_URL, client_kwargs={"timeout": 90, "trust_env": False},
                           **SETTINGS) if runtime else None
        records = []
        with threadpool_limits(limits=1):
            samples = list(panel(fit))
        for key, obs, warning in samples:
            alert = Alert(obs.instance, obs.tick, obs.tick, obs.tick+600, "panel") if warning else None
            reference = PreventionAgent(obs.instance).propose(obs, alert, None).disposition
            expected = "suggest_reserve" if reference == "request_reserve" else reference
            result = dict(status="unavailable" if not model else "skipped")
            elapsed = None
            if model and monotonic()+95 < deadline:
                start = monotonic()
                try:
                    result = ask(model, obs, warning)
                except Exception as exc:
                    result = dict(status="timeout" if "timeout" in type(exc).__name__.lower() else "unavailable")
                elapsed = round(monotonic()-start, 4)
            records.append(dict(key=key, pressure=obs.pressure, warning=warning, controller=reference,
                                seconds=elapsed, agree=result.get("action")==expected,
                                timely=result["status"]=="valid" and elapsed <= 60, **result))
        times = [r["seconds"] for r in records if r["seconds"] is not None]
        return dict(scope="offline_shadow", source="local_ollama" if runtime else "unavailable",
                    records=records, statuses=Counter(r["status"] for r in records),
                    abstentions=sum(not r["timely"] for r in records),
                    unsupported_requests=sum(r.get("overruled")=="suggest_reserve" for r in records),
                    agreement=sum(r["agree"] for r in records), timely_fraction=sum(r["timely"] for r in records)/8,
                    p50_p95_s=np.percentile(times, [50,95]).tolist() if times else None)
    return publish(out, inputs, build)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["compare"])
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-minutes", type=int, default=30)
    args = parser.parse_args()
    report = compare(args.fit, args.out, args.max_minutes)
    print({k:v for k,v in report.items() if k != "records"})
