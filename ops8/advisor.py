"""Select a cited diagnostic check. No arbitrary generated text or action execution."""

import json
from time import monotonic

import httpx

from . import nvidia

LOCAL_SECONDS = 8
CHECKS = {
    "queue_pressure": {
        "net_jobs": "Comparer les débits d’arrivée et de traitement sur les deux fenêtres.",
        "queue_depth": "Vérifier la profondeur et la progression de la tête de file.",
    },
    "gateway_only_errors": {
        "failed_spans": "Comparer les erreurs de la passerelle et les appels reçus par les commandes.",
    },
    "payment_latency": {
        "p95_ms": "Comparer le P95 des paiements au délai de commande.",
        "linked_spans": "Vérifier la durée des paiements dans les traces complètes.",
    },
}


def local(messages):
    body = dict(model="qwen3.5:4b", stream=False, think=False, format="json", messages=messages,
                options=dict(temperature=0, num_predict=128))
    with httpx.Client(trust_env=False, timeout=LOCAL_SECONDS) as client:
        response = client.post("http://127.0.0.1:11434/api/chat", json=body)
        response.raise_for_status()
        return response.json()["message"]["content"]


def advise(case, mode):
    result = dict(status="abstained", provider=None, authority=False)
    finding = case["finding"]
    if mode not in ("auto", "local") or finding not in CHECKS:
        return result
    supported = [h for h in case["hypotheses"] if h["code"] == finding and h["status"] == "supported"
                 and not h["contradictions"] and not h["missing"]]
    if len(supported) != 1:
        return result
    facts = [f for f in case["evidence"] if f["id"] in supported[0]["support"] and f["code"] in CHECKS[finding]]
    if not facts:
        return result
    aliases = {f"E{i}":f for i,f in enumerate(facts, 1)}
    # Never forward the case, numerical measurements, free text or persistent identifiers.
    payload = {"finding":finding, "observations":{k:v["code"] for k,v in aliases.items()}}
    messages = [dict(role="system", content=(
        'Choose the most informative observation for the next diagnostic check. '
        'Return ONLY JSON {"reference":"E1"} replacing E1 with one supplied observation key.')),
        dict(role="user", content=json.dumps(payload))]
    result["provider"] = "ollama"
    start = monotonic()
    try:
        try:
            content = local(messages)
            if monotonic()-start > LOCAL_SECONDS:
                raise TimeoutError()
        except (TimeoutError, httpx.TimeoutException):
            if mode != "auto":
                return dict(result, status="timeout")
            result.update(provider="nvidia", fallback="ollama_timeout")
            status, content = nvidia.chat(messages)
            if status != "connected":
                return dict(result, status=status)
        reply = json.loads(content)
        if not isinstance(reply, dict) or set(reply) != {"reference"}:
            return dict(result, status="invalid_response")
        fact = aliases[reply["reference"]]
        return dict(result, status="validated", reference=fact["id"], check=CHECKS[finding][fact["code"]])
    except httpx.HTTPError:
        return dict(result, status="unavailable")
    except (KeyError, IndexError, TypeError, ValueError):
        return dict(result, status="invalid_response")
