"""Select a cited diagnostic check. No arbitrary generated text or action execution."""

import json
from time import monotonic

import httpx

from . import nvidia
from ops81.catalog import GUIDES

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


def grounded(case, facts):
    from ops81.memory import digest, guide_documents
    knowledge = case["knowledge"]
    if knowledge["status"] != "ready":
        return None
    approved = {doc["key"]:digest(doc) for doc in guide_documents()}
    # Each option binds a current observation to exactly one vetted procedure.
    options = {}
    for hit in knowledge["runbooks"]:
        for guide in GUIDES:
            if (guide.finding != case["finding"] or hit["versions"] != case["versions"]
                    or hit.get("ref") != approved[guide.key] or not 0 < hit["approved_at"] <= knowledge["cutoff"]
                    or any(hit[k] != getattr(guide, k) for k in ("key", "revision", "purpose", "observation", "check"))):
                continue
            references = [f["id"] for f in facts if f["code"] == guide.observation]
            if references:
                options[f"R{len(options)+1}"] = (guide, hit["ref"], references)
    return options


def precedents(case, options):
    """Associate only locally retrieved recoveries that share a diagnostic signal."""
    memory = case["knowledge"]["incidents"]
    return {label:next((m["ref"] for m in memory
                        if guide.observation in m["observations"] and m["versions"] == case["versions"]
                        and m["resolved_at"] < case["cutoff"] and m["outcome"] == "recovery_observed"
                        and m["approved_at"] <= case["knowledge"]["cutoff"]), None)
            for label,(guide,_,_) in options.items()}


def advise(case, mode="nvidia"):
    result = dict(status="abstained", provider=None, authority=False)
    finding = case["finding"]
    if mode not in ("nvidia", "auto", "local") or finding not in CHECKS:
        return result
    supported = [h for h in case["hypotheses"] if h["code"] == finding and h["status"] == "supported"
                 and not h["contradictions"] and not h["missing"]]
    if len(supported) != 1:
        return result
    facts = [f for f in case["evidence"] if f["id"] in supported[0]["support"] and f["code"] in CHECKS[finding]]
    if not facts:
        return result
    options = grounded(case, facts) if "knowledge" in case else None
    if "knowledge" in case and not options:
        return dict(result, status="no_approved_check")
    aliases = {f"E{i}":f for i,f in enumerate(facts, 1)}
    # Only locally defined categories and temporary citation labels reach providers.
    if options:
        from ops812.context import citations
        prior = precedents(case, options)
        links = {k:citations(case, guide.key) for k,(guide,_,_) in options.items()}
        payload = dict(finding=finding, checks={
            k:dict(observation=g.observation, purpose=g.purpose, prior_recovery=bool(prior[k]))
            for k,(g,_,_) in options.items()})
        for label, link in links.items():
            if link:
                payload["checks"][label].update(documented=bool(link["passage"]),
                                                observed_path=link["path_corroborated"])
        subject, example = "reviewed diagnostic check", "R1"
    else:
        payload = {"finding":finding, "observations":{k:v["code"] for k,v in aliases.items()}}
        subject, example = "observation for the next diagnostic check", "E1"
    messages = [dict(role="system", content=(
        f'Choose the most informative {subject}. Return ONLY JSON '
        f'{{"reference":"{example}"}} replacing {example} with one supplied key.')),
        dict(role="user", content=json.dumps(payload))]
    result["provider"] = "nvidia" if mode == "nvidia" else "ollama"
    start = monotonic()
    try:
        if mode != "nvidia":
            try:
                content = local(messages)
                if monotonic()-start > LOCAL_SECONDS:
                    raise TimeoutError()
            except (TimeoutError, httpx.TimeoutException):
                if mode != "auto":
                    return dict(result, status="timeout")
                result.update(provider="nvidia", fallback="ollama_timeout")
        if result["provider"] == "nvidia":
            status, content = nvidia.chat(messages)
            if status != "connected":
                return dict(result, status=status)
        reply = json.loads(content)
        if not isinstance(reply, dict) or set(reply) != {"reference"}:
            return dict(result, status="invalid_response")
        if options:
            guide, ref, references = options[reply["reference"]]
            return dict(result, status="validated", references=references, runbook=ref,
                        precedent=prior[reply["reference"]], check=guide.check, revision=guide.revision,
                        **links[reply["reference"]])
        fact = aliases[reply["reference"]]
        return dict(result, status="validated", reference=fact["id"], check=CHECKS[finding][fact["code"]])
    except httpx.HTTPError:
        return dict(result, status="unavailable")
    except (KeyError, IndexError, TypeError, ValueError):
        return dict(result, status="invalid_response")
