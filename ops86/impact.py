"""Separate observed scope from a model's conditional interpretation of impact."""

import json
import math
import re
from time import monotonic

import httpx

from ops88.agents import METRICS
from ops88.reasoning import packet


def number(value):
    return f"{value:.2f}".rstrip("0").rstrip(".").replace(".",",")


def evidence(case):
    facts = case["evidence"]
    service = case["service"]
    scope = "host" if case["app"]=="host" else "probe" if case.get("probe") else "service"
    entries = case.get("inquiry",{}).get("entries",{})
    refs, docs, lines = [], [], []
    # Only supported categories are relevant for impact. Passing a rejected
    # mechanism alongside actual symptoms can make the model treat it as fact.
    signals = sorted({h["cause"] for h in packet(case).get("hypotheses",[])
                      if h["state"] in ("symptom","supported")})
    context = dict(scope=scope, recovered=case.get("resolved") is not None,
                   customer_counts="unknown",signals=signals)
    if scope=="host":
        lines.append(f"{service.upper()} du poste : {number(facts['observed'])} % à la confirmation "
                     f"(seuil : {number(facts['threshold'])} %).")
        refs.extend(k for k,e in entries.items() if e["signal"]==service)
    for key,metric in facts.get("evidence",{}).items():
        if metric["service"]!=service or not metric["breach"]:
            continue
        refs.extend(k for k,e in entries.items() if e["source"]==key)
        docs.extend(metric["documents"])
        value,limit = metric["observed"],metric["threshold"]
        if metric["metric"]=="error_rate":
            count = metric["count"]
            errors = round(value*count)
            population = "contrôles de disponibilité" if scope=="probe" else "réponses HTTP observées"
            rate = f"{number(value*100)} %"
            if count>0 and math.isclose(errors/count,value,abs_tol=1e-9):
                lines.append(f"Sur {count} {population}, {errors} échecs ({rate}, seuil : {number(limit*100)} %).")
            else:
                lines.append(f"Taux d’échec des {population} : {rate} (seuil : {number(limit*100)} %).")
            if count>1 and "last" in metric and "first" in metric:
                span = metric["last"]-metric["first"]
                lines.append(f"Les relevés à la confirmation couvrent {number(span)} s.")
            context["errors"] = "all" if value==1 else "some"
        else:
            title,unit = METRICS[metric["metric"]]
            scale = 100 if unit=="%" else 1
            suffix = " "+unit if unit else ""
            lines.append(f"{title} : {number(value*scale)}{suffix} (seuil : {number(limit*scale)}{suffix}).")
    latest = facts.get("latest_fields",{}).get("status")
    if scope=="probe" and latest is not None:
        if case["reason"] in ("Connexion impossible","Délai de connexion dépassé"):
            lines.append("Dernier contrôle à la confirmation : "+case["reason"].lower()+".")
            context["last_probe"] = "unreachable"
        else:
            lines.append(f"Dernier contrôle à la confirmation : HTTP {latest}.")
            context["last_probe"] = "responding" if latest<400 else "error"
    if not lines:
        lines.append(f"Signal à la confirmation : {case['reason']}.")
    if scope=="probe":
        lines.append("La sonde teste une route locale. Ce taux ne mesure pas la part des clients touchés."
                     if "errors" in context else "La sonde teste une route locale, pas le parcours des clients.")
    elif scope=="host":
        lines.append("Ces mesures ne permettent pas d’attribuer un ralentissement à une application.")
    else:
        upstream = [s for s in facts.get("potential_impact",{}) if s!=service]
        if upstream:
            lines.append("Services appelants potentiellement concernés, sans impact confirmé : "+", ".join(upstream)+".")
        lines.append("Le nombre d’utilisateurs touchés n’est pas mesuré.")
    if context["recovered"]:
        elapsed = round(case["resolved"]-case["opened"])
        lines.append(f"L’alerte a été clôturée {elapsed} s après sa confirmation. "
                     "Ce délai ne mesure pas la durée d’une indisponibilité.")
    else:
        lines.append("Le rétablissement n’est pas encore confirmé.")
    sources = [dict(ref=k,**facts["citations"][k]) for k in dict.fromkeys(docs) if k in facts.get("citations",{})]
    return "\n".join(lines),list(dict.fromkeys(refs)),sources,context


PROMPT = """Analyse l'impact possible du signal, en français. JSON uniquement avec deux chaînes.
"impact" : une phrase de forme Si …, les utilisateurs pourraient … . Ne suppose aucun impact avéré.
"verification" : une question finissant par ? pour vérifier cet impact dans les journaux des requêtes clients réelles.
Ne propose ni action système ni cause. Sans chiffres, noms propres ou identifiants. Vingt mots par phrase."""


def validated(reply,scope):
    if not isinstance(reply,dict) or set(reply)!={"impact","verification"}:
        return False
    for sentence in reply.values():
        if not isinstance(sentence,str) or not re.fullmatch(r"[A-Za-zÀ-ÿŒœ’' ,\-]{15,240}[.?]",sentence):
            return False
        if re.search(r"supprim|modifi|exécut|redémarr|arrêter|déploy|désactiv|lancer|bloquez|effacer|rollback|commande système",
                     sentence,re.I):
            return False
    impact = reply["impact"].casefold()
    if not impact.startswith(("si ","s’","s'")) or "pourraient" not in impact.split() or not impact.endswith("."):
        return False
    if scope=="probe" and not ("sonde" in impact and re.search("route|chemin|parcours|accès|point de terminaison",impact)):
        return False
    return reply["verification"].endswith("?") and bool(re.search(
        "journaux|requêtes|transactions|trafic|client|traces|utilisateur|sessions|logs|parcours",
        reply["verification"],re.I))


def local_impact(messages):
    body = dict(model="qwen3.5:4b",stream=False,think=False,format="json",messages=messages,
                options=dict(temperature=0,num_predict=128))
    with httpx.Client(trust_env=False,timeout=75) as client:
        response = client.post("http://127.0.0.1:11434/api/chat",json=body)
        response.raise_for_status()
        return response.json()["message"]["content"]


def answer_impact(case, provider, complete):
    facts,refs,sources,context = evidence(case)
    result = dict(topic="impact",subject=case["service"],facts=facts,text=facts,references=refs,
                  sources=sources,provider=provider,status="local",steps=[],authority=False)
    if provider=="off":
        return result
    instructions = {
        "probe":"Seule la sonde HTTP est mesurée. Mentionne explicitement la condition que les clients partagent la route de la sonde. Vérifie le trafic client, pas la sonde.",
        "host":"La mesure concerne le poste. Explique la conséquence seulement si l’application utilise la ressource sous pression.",
        "service":"La mesure concerne un service. Explique la conséquence seulement pour les parcours qui en dépendent.",
    }
    messages = [dict(role="system",content=PROMPT+"\n"+instructions[context["scope"]]),
                dict(role="user",content=json.dumps(context))]
    start = monotonic()
    status,reply = complete(provider,messages,local=local_impact)
    result["elapsed_ms"] = round((monotonic()-start)*1000)
    if status=="connected" and validated(reply,context["scope"]):
        result.update(status="validated",interpretation=reply["impact"],verification=reply["verification"],
                      text="\n".join((facts,reply["impact"],reply["verification"])))
    else:
        result["status"] = "rejected" if status=="connected" else status
    return result
