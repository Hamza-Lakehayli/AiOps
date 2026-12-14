"""Local evidence and bounded, optional inference for the live investigator."""

from datetime import datetime
from difflib import get_close_matches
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


def completion(provider, messages):
    try:
        if provider == "nvidia":
            status, content = nvidia.chat(messages)
            if status != "connected":
                return status, None
        elif provider == "local":
            content = advisor.local(messages)
        else:
            return "local", None
        if not isinstance(content, str) or len(content) > 1500:
            return "rejected", None
        return "connected", json.loads(content)
    except (httpx.HTTPError, TimeoutError):
        return "unavailable", None
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        return "rejected", None


def recommend(case, provider):
    options = analysis(case)["choices"]
    result = dict(provider=provider, status="local", check=CHECKS[options[0]], authority=False)
    if provider == "off":
        return result
    messages = [dict(role="system", content='Select one diagnostic check. Return only JSON {"check":"name"} using an exact supplied name.'),
                dict(role="user", content=json.dumps({"available_checks":options}))]
    status, reply = completion(provider, messages)
    if isinstance(reply,dict) and set(reply) == {"check"} and reply["check"] in options:
        return dict(result, status="validated", choice=reply["check"], check=CHECKS[reply["check"]])
    return dict(result, status="rejected" if status == "connected" else status)


TOPICS = {
    "resolve": "resoudre solution corriger reparer regler remede remedier retablir depanner faire agir fix resolve solve",
    "next": "ensuite apres verifie verifier controle procedure prochaine suite piste check next tester",
    "missing": "manque manquent manquant manquantes absent lacune incertitude missing",
    "timeline": "quand depuis combien temps duree heure resolu termine when duration maintenant encore actuellement retabli",
    "impact": "impact affecte affectes touche touches clients client consequences customer impactes risque risques utilisateurs",
    "path": "dependance dependances appel appels trace traces parcours chemin path",
    "docs": "documentation source sources document documents preuve preuves reference seuil guide runbook",
    "lock": "verrou verrous blocage lock contention",
    "pool": "pool connexions acquisition fuite",
    "sql": "sql attente database bdd base",
    "why": "pourquoi cause origine raison signal diagnostic incident explique probleme panne why alerte alert erreur lenteur cpu ram disque",
}


def intent(question):
    text = normalize("NFKD", question.casefold()).encode("ascii","ignore").decode()
    words = set(re.findall("[a-z]+", text))
    if words.intersection({"redemarre","supprime","execute","restart","delete","modifie","lance","arrete"}):
        return "action"
    if words.intersection({"combien","nombre"}) and words.intersection({"clients","personnes","utilisateurs"}):
        return "impact"
    # Tolerate transpositions and insertions such as "resourdre", without
    # matching substrings of unrelated words or passing the text to a model.
    for topic, keywords in TOPICS.items():
        vocabulary = keywords.split()
        if words.intersection(vocabulary) or any(get_close_matches(w, vocabulary, n=1, cutoff=.84)
                                                for w in words if len(w) >= 6):
            return topic
    if words.intersection({"quoi","arrive","passe","logs","pb","what","happened"}):
        return "why"
    return "unknown"


def measurement(metric, value):
    if metric in ("cpu","error_rate"):
        return f"{value*100:g} %"
    return f"{value:g}"


def observations(case, topic):
    facts = case["evidence"]
    service = case["service"]
    lines, refs = [], []
    if case["app"] == "host":
        lines.append(f"{service.upper()} : {facts['observed']:g} % à la confirmation, seuil de {facts['threshold']:g} %.")
        if case.get("current") is not None:
            lines.append(f"Dernier relevé du poste : {case['current']:g} %.")
    else:
        lines.append(f"{service} : {REASONS.get(case['reason'],case['reason'])} à la confirmation.")
    for item in facts.get("evidence", {}).values():
        metric = item["metric"]
        if not item["breach"] and topic not in ("docs","pool","sql","why"):
            continue
        value = measurement(metric,item["observed"])
        limit = measurement(metric,item["threshold"])
        lines.append(f"{item['service']} · {METRICS[metric]} : {value} (alerte si {item['comparator']} {limit}).")
        refs.extend(item["documents"])
    db = facts.get("database")
    if db and db["lock_wait_ms"] is not None:
        lines.append(f"Attente de verrou SQL : {db['lock_wait_ms']:g} ms, seuil de {db['limit_ms']:g} ms.")
        refs.append(db["document"])
        if db["mechanism"]:
            lines.append("La contention est étayée, mais la transaction responsable reste à identifier.")
    elif topic in ("lock","sql") or db:
        lines.append("Aucune attente de verrou SQL mesurée sur cette requête. La latence seule ne prouve pas une contention.")
    if topic == "pool":
        fields = facts.get("latest_fields",{})
        if not {"db_used","db_wait_ms"} <= fields.keys():
            lines.append("Il manque le couple occupation du pool et attente d’acquisition sur cette observation.")
        lines.append("Une fuite de connexions n’est pas démontrée.")
    if topic == "timeline":
        lines.append("Ouverture : "+datetime.fromtimestamp(case["opened"]).strftime("%d/%m/%Y à %H:%M:%S")+".")
    if case.get("resolved") is not None:
        elapsed = round(case["resolved"]-case["opened"])
        lines.append(f"Retour à la normale confirmé après {elapsed} s. Aucune correction précise n’est attestée par ce retour.")
    elif topic == "timeline":
        lines.append("Aucun retour à la normale confirmé.")
    if topic in ("impact","path"):
        upstream = [s for s in facts.get("potential_impact",{}) if s != service]
        if upstream:
            lines.append("Services potentiellement concernés : "+", ".join(upstream)+".")
        for edge in facts.get("observed_links",[])[:5]:
            lines.append(f"{edge['source']} → {edge['target']} : {edge['count']} trace(s) sur les cinq minutes avant confirmation.")
        if topic == "path" and not facts.get("observed_links"):
            lines.append("Aucun lien parent-enfant observé dans ce dossier.")
        lines.append("Le nombre de clients touchés n’est pas mesuré.")
    if topic == "missing":
        missing = [f"{k} : {', '.join(v)}" for k,v in facts.get("missing", {}).items() if v]
        lines.append("Mesures absentes : "+" ; ".join(missing) if missing else
                     "Les règles ne signalent pas de champ manquant. Cela ne valide pas la cause profonde.")
    if topic == "why" and not (db and db["mechanism"]):
        lines.append("Ces observations ne suffisent pas à confirmer la cause profonde.")
    refs.extend(s["document"] for s in facts.get("signatures",[]))
    citations = facts.get("citations",{})
    if topic == "docs":
        refs.extend(citations)
        if not citations:
            lines.append("Ce dossier ne contient pas de passage documentaire.")
    sources = [dict(ref=r, **citations[r]) for r in dict.fromkeys(refs) if r in citations]
    return "\n".join(lines), sources


# Models may compose diagnostic steps, never the incident facts or an instruction
# to change the system. Each step needs a verb and an incident-specific object.
VERBS = "Vérifier Comparer Identifier Examiner Relever Consulter Mesurer Observer Rechercher Analyser Contrôler Corréler Repérer Inspecter Lister"
COMMON = """à au aux avec avant après pendant lors depuis dans sur par pour de du des en entre et ou puis
la le les l d un une leur leurs chaque même ces cette ce son sa ses plus moins que qui rapport
service services incident période pic pics charge activité évolution valeurs valeur seuil seuils
durée durées temps moyen moyenne maximal maximum début fin niveau taux nombre fréquence
retour normale normal variations variation changements récents changement récent état présence
journaux logs données mesures historiques disponibles observées fenêtre référence confirmation
actuel actuelle actuels actuelles élevé élevée élevés élevées principaux principales inhabituels
consommateurs observé observée observés relevés évolution dernières derniers minute minutes
habituel habituelle habituelles habituels impact erreur erreurs système application métriques
si pendant vers tendance tendances risque risques récidive détecter isoler identifier repérer"""
OBJECTS = {
    "cpu":"CPU processeur processus consommation utilisation ressources tâches charge processeurs cœurs gourmands consommant",
    "ram":"RAM mémoire processus consommation utilisation ressources applications allocation disponible",
    "disk":"disque espace libre occupation fichiers volumes répertoires taille croissance stockage",
    "host":"processus consommation ressources système utilisation machine",
    "lock":"SQL verrous verrou attentes attente transactions transaction bloquantes bloquante bloquées bloquée requêtes requête sessions session blocage contention blocages base actives longues maintiennent bloquants",
    "pool":"pool connexions connexion occupation acquisition attente attentes emprunts restitution actives libres saturation",
    "latency":"latence délais délai réponse réponses requête requêtes lentes lents appels dépendances traces trace segments rapides latences distribuées anormales percentiles dépendance",
    "errors":"HTTP erreurs erreur codes code statut requêtes réponses serveur échecs réussies accès",
    "reachability":"disponibilité port écoute serveur route santé sonde adresse réponse réponses HTTP connexion réseau configuration configuré configurée accessibilité connexions répond sondes entrantes",
    "capacity":"file profondeur attente entrées sorties arrivées traitement traitements débits débit tâches progression consommateurs",
    "visibility":"collecte couverture fraîcheur horodatage télémétrie lacunes manquantes absentes sources échantillons",
    "documentation":"documentation procédure guide version versions signatures codes correspondance",
}


def proposed_steps(provider, topic, focus, resolved):
    vocabulary = OBJECTS[focus]
    prompt = (
        'Tu es ingénieur de fiabilité. Propose deux contrôles précis en lecture seule pour le sujet indiqué. '
        'Écris deux phrases courtes en français naturel et grammatical, avec articles et prépositions. '
        'Exemple de style pour un autre sujet : {"steps":["Examiner les journaux du service pendant le pic.",'
        '"Comparer la durée des appels avant et après le pic."]} '
        'Réponds uniquement en JSON. Chaque phrase commence par un verbe à l’infinitif. '
        'Une seule vérification par phrase, sans chiffre ni commande. Si le service est rétabli, '
        'rechercher un risque de récidive. Ne pas affirmer de cause ni de mesure. '
        'Utilise seulement le lexique fourni : un verbe initial, un ou deux termes du sujet et les mots '
        'de liaison et de contexte utiles. Ne juxtapose jamais de mots clés. '
        'Respecte la priorité fournie. Ne suppose aucun changement de configuration ou déploiement.'
    )
    # No interpolation of case data, user text, document passages or client history.
    messages = [dict(role="system",content=prompt),dict(role="user",content=json.dumps(
        dict(intent=topic, check=focus, recovered=resolved, verbes=VERBS, sujet=vocabulary, contexte=COMMON,
             priorite={"cpu":"processus les plus consommateurs de CPU", "lock":"transaction bloquante",
                       "reachability":"port du serveur et réponse de la sonde"}.get(focus,focus)),
        ensure_ascii=False))]
    status, reply = completion(provider, messages)
    if status != "connected":
        return status, []
    if not isinstance(reply,dict) or set(reply) != {"steps"} or not isinstance(reply["steps"],list):
        return "rejected", []
    steps = reply["steps"]
    if not 1 <= len(steps) <= 2:
        return "rejected", []
    anchors = set(vocabulary.casefold().split())
    allowed = anchors.union(COMMON.split())
    validated = []
    for step in steps:
        if not isinstance(step,str) or not re.fullmatch(r"[A-Za-zÀ-ÿœŒ’' ,\-]{8,160}\.?",step):
            return "rejected", []
        words = re.findall(r"[a-zà-ÿœ]+",step.casefold())
        if (len(words) < 3 or words[0] not in VERBS.casefold().split()
                or not anchors.intersection(words) or not allowed.issuperset(words[1:])):
            return "rejected", []
        validated.append(step.rstrip(". ")+".")
    return "validated", list(dict.fromkeys(validated))


def recovery(case, focus):
    facts = case["evidence"]
    if case.get("resolved") is not None:
        if case["app"] == "host" and case["service"] == "cpu":
            return ("Cet épisode est clos. Pour limiter le risque de récidive, rapprocher l’heure du pic des tâches "
                    "planifiées. Si plusieurs traitements se chevauchent, étudier leur décalage avec leur responsable.")
        return "Pour prévenir une récidive, comparer la période de l’alerte à celle du retour à la normale avant d’envisager un changement."
    if case["app"] == "host":
        return f"Vérifier ensuite que {case['service'].upper()} reste sous {facts['threshold']:g} % pendant trois relevés consécutifs."
    db = facts.get("database")
    if focus == "lock" and db:
        return (f"Si le blocage persiste, faire examiner la transaction bloquante par le responsable de la base. "
                f"Vérifier ensuite une attente sous {db['limit_ms']:g} ms et trois requêtes consécutives dans les limites.")
    criteria = []
    for item in facts.get("evidence",{}).values():
        if item["service"] == case["service"] and item["breach"]:
            metric = item["metric"]
            comparator = "<" if item["comparator"] == ">=" else "≤"
            criteria.append(f"{METRICS[metric]} {comparator} {measurement(metric,item['threshold'])}")
    if focus == "reachability":
        criteria.append("réponse de la sonde HTTP sans erreur")
    limits = " : "+", ".join(criteria) if criteria else " dans les limites du service"
    return f"Pour confirmer le rétablissement, vérifier trois observations consécutives{limits}."


def answer(case, question, provider="off", previous=None):
    topic = intent(question)
    result = dict(provider=provider, status="local", authority=False, topic=topic, sources=[], steps=[])
    if topic == "action":
        return dict(result,text="Cette console ne peut pas exécuter d’action. Demandez « Que vérifier avant d’intervenir ? ».")
    if topic == "unknown":
        return dict(result,text=f"Sur {case['service']}, voulez-vous comprendre l’alerte « {REASONS.get(case['reason'],case['reason'])} » "
                                "ou vérifier comment rétablir le service ?")
    text, sources = observations(case,topic)
    result.update(text=text,sources=sources)
    if topic in ("docs","timeline"):
        return result
    choices = analysis(case)["choices"]
    if topic == "next" and previous in choices and len(choices) > 1:
        choices.remove(previous)
    check = topic if topic in choices else choices[0]
    focus = check
    if check == "host" and case["app"] == "host" and case["service"] in ("cpu","ram","disk"):
        focus = case["service"]
    status, steps = "local", []
    if provider != "off":
        status, steps = proposed_steps(provider,topic,focus,case.get("resolved") is not None)
    if not steps:
        steps = [CHECKS[check]]
    result.update(check=check,status=status,steps=steps)
    if topic in ("resolve","next"):
        result["recovery"] = recovery(case,focus)
    result["facts"] = text
    result["text"] = "\n".join([text,*steps,result.get("recovery","")]).strip()
    return result
