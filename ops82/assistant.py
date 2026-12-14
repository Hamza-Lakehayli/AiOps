"""Constrained reranking and selection of one local follow-up, with no execution access."""

import json
from time import monotonic

import httpx

from ops8 import advisor, nvidia
from .rank import CHECKS

FOLLOW_UP = {
    "checkout_latency": ("resource_overlap", "trace_coverage", "recent_change"),
    "checkout_errors": ("trace_coverage", "recent_change"),
    "fulfilment_delay": ("compare_rates", "recent_change"),
}


def messages(case, assessment):
    # Never include the deterministic ordering, raw values, trace IDs, filenames or user text.
    choices = {}
    for candidate in sorted(assessment["candidates"], key=lambda c:c["code"]):
        choices[candidate["code"]] = {t["predicate"]:t["result"] for t in candidate["tests"]}
    context = case.get("application_context", {})
    knowledge = case.get("knowledge", {})
    payload = dict(symptom=case["family"], checks=choices, tools=FOLLOW_UP[case["family"]],
                   compatible_documentation=bool(context.get("documentation", {}).get("hits")),
                   reviewed_precedent=bool(knowledge.get("incidents")))
    prompt = (
        'Rank up to three plausible immediate explanations using these observations. '
        'Use only check names for which all predicates support the explanation. '
        'Prefer a specific measured bottleneck over its generic symptom. Do not infer leaks or deployments. '
        'If no explanation is supported or mechanisms conflict, abstain with an empty list. '
        'Select one follow-up tool from tools. Return only JSON: {"ranking":["name"],"tool":"tool_name"}.'
    )
    return [dict(role="system", content=prompt), dict(role="user", content=json.dumps(payload))]


def rerank(case, assessment, provider):
    if provider not in ("off", "local", "nvidia"):
        raise ValueError("Unknown provider")
    fallback = dict(provider=provider, status="disabled", ranking=None, tool=None)
    if provider == "off":
        return fallback
    request = messages(case, assessment)
    started = monotonic()
    try:
        if provider == "nvidia":
            status, content = nvidia.chat(request)
            if status != "connected":
                return dict(fallback, status=status)
        else:
            content = advisor.local(request)
        if monotonic()-started > (20 if provider == "nvidia" else advisor.LOCAL_SECONDS):
            return dict(fallback, status="timeout")
        reply = json.loads(content)
        if not isinstance(reply, dict) or set(reply) != {"ranking", "tool"}:
            return dict(fallback, status="invalid_response")
        ranking = reply["ranking"]
        if (not isinstance(ranking, list) or len(ranking) > 3 or any(type(k) is not str for k in ranking)
                or len(set(ranking)) != len(ranking) or reply["tool"] not in FOLLOW_UP[case["family"]]
                or not set(ranking) <= set(assessment["ranking"])):
            return dict(fallback, status="rejected")
        return dict(provider=provider, status="validated", ranking=ranking, tool=reply["tool"])
    except httpx.TimeoutException:
        return dict(fallback, status="timeout")
    except httpx.HTTPError:
        return dict(fallback, status="unavailable")
    except (ValueError, TypeError, KeyError, IndexError):
        return dict(fallback, status="invalid_response")


def follow_up(case, probes, tool, leading):
    facts = probes["facts"]
    if tool == "resource_overlap":
        pool, cpu = facts["db_pool"], facts["cpu_ratio"]
        paired = probes["pending"]["paired"]
        both = [r for r in paired if "cpu_ratio" in r]
        result = dict(references=[pool["id"], cpu["id"]], measured_wait=pool["value"] is not None,
                      measured_cpu=cpu["value"] is not None, simultaneous_samples=len(both),
                      simultaneous_pressure=sum(r["db_used"] >= .95*r["db_limit"] and r["db_wait_ms"] >= 500
                                                and r["cpu_ratio"] >= .90 for r in both) if both else None)
    elif tool == "trace_coverage":
        paths = facts["paths"]
        counts = paths["value"]["counts"]
        slow = counts.get("slow", 0)
        result = dict(references=[paths["id"]], unmatched_slow=slow-counts.get("matched_slow", 0),
                      failed_without_order_error=counts.get("errors", 0)-counts.get("order_errors", 0))
    elif tool == "compare_rates":
        before, now = facts["baseline_worker"], facts["current_worker"]
        result = dict(references=[before["id"], now["id"]])
        for k in ("arrivals", "completions"):
            old, current = before["value"][k], now["value"][k]
            result[k+"_ratio"] = round(current/old, 3) if old and current is not None else None
    elif tool == "recent_change":
        changes = next(f for f in case["evidence"] if f["code"] == "recent_changes")
        result = dict(references=[changes["id"]], count=len(changes["value"]), causality="unverified")
    else:
        raise ValueError("Unregistered operation")
    return dict(**result, tool=tool, next_check=CHECKS[leading], authority=False)
