"""Local incident explanations and optional selection of an allowlisted check."""

import json
import re
from unicodedata import normalize

import httpx

from ops8 import advisor, nvidia

CHECKS = {
    "lock":"Attente de verrou mesurée pendant une requête lente. Comparer les transactions bloquantes, sans conclure à une fuite de connexions.",
    "reachability":"Vérifier que le serveur écoute sur le port configuré et que la route de santé répond.",
    "latency":"Comparer la durée de la requête avec les temps des dépendances sur la même trace.",
    "errors":"Comparer les erreurs serveur avec les changements récents et les requêtes réussies.",
    "pool":"Comparer l’occupation et l’attente d’acquisition. La saturation ne démontre pas une fuite.",
    "capacity":"Comparer les entrées et les fins de traitement pour distinguer surcharge et blocage.",
    "host":"Comparer la consommation des processus aux ressources disponibles sur la machine.",
    "documentation":"Vérifier la procédure citée et la version du service avant de conclure.",
    "visibility":"Vérifier les mesures absentes et la fraîcheur de la collecte.",
}
REASONS = dict(pool_pressure="pression sur les connexions", backlog="file engorgée", cpu_pressure="pression CPU",
               timeout="délai dépassé", latency_p95="latence P95", error_rate="taux d’erreur")
METRICS = dict(db_limit="connexions occupées", db_wait="attente SQL (ms)", queue_depth="profondeur de file",
               oldest_age="âge de tête (s)",cpu="ratio CPU",timeout="durée (ms)",latency_p95="P95 (ms)",
               error_rate="proportion d’erreurs")


def analysis(case):
    facts = case["evidence"]
    choices = []
    if case["app"] == "host":
        choices = ["host", "visibility"]
    else:
        if facts.get("database", {}).get("mechanism") == "relation_lock":
            choices.append("lock")
        if case["reason"] in ("Connexion impossible", "Délai de connexion dépassé"):
            choices.append("reachability")
        if case["reason"].startswith("HTTP "):
            choices.append("errors")
        for item in facts.get("hypotheses", []):
            if item["status"] == "supported":
                choices.append({"pool_pressure":"pool", "cpu_pressure":"host", "backlog":"capacity",
                                "timeout":"latency", "error_rate":"errors", "latency_p95":"latency"}[item["cause"]])
        if facts.get("signatures"):
            choices.append("documentation")
        if facts.get("missing") or not choices:
            choices.append("visibility")
    choices = list(dict.fromkeys(choices))
    return dict(choices=choices, checks=[CHECKS[c] for c in choices], authority=False)


def recommend(case, provider):
    options = analysis(case)["choices"]
    result = dict(provider=provider, status="local", check=CHECKS[options[0]], authority=False)
    if provider == "off":
        return result
    # Never transmit URLs, app names, identifiers, documents, questions or measured values.
    messages = [dict(role="system", content='Select one diagnostic check. Return only JSON {"check":"name"} using an exact supplied name.'),
                dict(role="user", content=json.dumps({"available_checks":options}))]
    try:
        if provider == "nvidia":
            status, content = nvidia.chat(messages)
            if status != "connected":
                return dict(result, status=status)
        elif provider == "local":
            content = advisor.local(messages)
        else:
            raise ValueError("Unknown provider")
        answer = json.loads(content)
        if isinstance(answer,dict) and set(answer) == {"check"} and answer["check"] in options:
            return dict(result, status="validated", check=CHECKS[answer["check"]])
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return dict(result, status="unavailable")
    return dict(result, status="rejected")


def answer(case, question):
    text = normalize("NFKD",question.casefold()).encode("ascii","ignore").decode()
    evidence = case["evidence"]
    if re.search(r"redemarre|supprime|execute|restart|delete|modifie", text):
        return "Aucune action n’est disponible dans cette console."
    if re.search(r"sql|verrou|attente|lock|database",text):
        db = evidence.get("database")
        if not db or db["lock_wait_ms"] is None:
            return "Aucune attente de verrou SQL mesurée pour cette requête. Sa lenteur seule ne prouve pas une contention."
        return (f"Attente de verrou observée : {db['lock_wait_ms']:.1f} ms, limite documentaire "
                f"{db['limit_ms']:g} ms. Le déclencheur sous-jacent reste à vérifier.")
    if re.search(r"manqu|missing|incertain|lacune",text):
        missing = [f"{k} : {', '.join(v)}" for k,v in evidence.get("missing", {}).items()]
        return "Mesures absentes : "+" ; ".join(missing) if missing else "Aucune lacune identifiée par les règles. La cause profonde reste à confirmer."
    if re.search(r"faire|verifi|ensuite|next|procedure",text):
        return " ".join(analysis(case)["checks"])
    if re.search(r"impact|affect|depend|trace|parcours",text):
        potential = list(evidence.get("potential_impact", {}))
        return f"Observation sur {case['service']}. " + ("Impact possible : "+", ".join(potential) if potential else
                "Aucun autre service affecté n’est démontré. Le nombre de clients touchés est inconnu.")
    if re.search(r"cause|pourquoi|why|preuve|signal|diagnostic|origine",text):
        observations = [f"{METRICS.get(v['metric'],v['metric'])} : {round(v['observed'],3)} {v['comparator']} {v['threshold']}"
                        for v in evidence.get("evidence", {}).values() if v["breach"]]
        reason = REASONS.get(case["reason"],case["reason"])
        return f"Signal confirmé : {reason}. " + (" ; ".join(observations)+". " if observations else "") + "Le déclencheur sous-jacent reste à vérifier."
    return "Je peux expliquer le signal, son impact potentiel, les mesures manquantes et les vérifications à effectuer."
