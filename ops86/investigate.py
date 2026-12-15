"""Local evidence and bounded, optional inference for the live investigator."""

from datetime import datetime
from difflib import get_close_matches
import json
import re
from time import monotonic
from unicodedata import normalize

import httpx

from ops8 import nvidia
from ops88.agents import FOCUS
from ops88.reasoning import comparison, finding, packet, recommend_local, references
from . import advisor
from .guidance import linked, procedures, verification
from .impact import answer_impact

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
               queue_depth="profondeur de file hors limite",oldest_age="âge de tête hors limite",
               timeout="délai dépassé", latency_p95="latence P95", error_rate="taux d’erreur")
METRICS = dict(db_limit="connexions occupées", db_wait="attente SQL (ms)", queue_depth="profondeur de file",
               oldest_age="âge de tête (s)",cpu="ratio CPU",timeout="durée (ms)",latency_p95="P95 (ms)",
               error_rate="proportion d’erreurs")


def analysis(case):
    facts = case["evidence"]
    choices = []
    if case["app"] == "host":
        choices = ["host", "visibility"]
    elif "inquiry" in case:
        if case["reason"] in ("Connexion impossible", "Délai de connexion dépassé"):
            choices.append("reachability")
        for h in case["inquiry"]["candidates"]:
            if h["state"] in ("supported","symptom"):
                choices.append(FOCUS[h["cause"]])
        if facts.get("missing") or not choices:
            choices.append("visibility")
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


def completion(provider, messages, *, local=None):
    try:
        if provider == "nvidia":
            status, content = nvidia.chat(messages)
            if status != "connected":
                return status, None
        elif provider == "local":
            content = (local or advisor.local)(messages)
        else:
            return "local", None
        if not isinstance(content, str) or len(content) > 1500:
            return "rejected", None
        return "connected", json.loads(content)
    except (httpx.TimeoutException, TimeoutError):
        return "timeout", None
    except httpx.HTTPError:
        return "unavailable", None
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        return "rejected", None


def recommend(case, provider):
    options = analysis(case)["choices"]
    result = dict(provider=provider, status="local", check=CHECKS[options[0]], authority=False)
    if provider == "off":
        return result
    messages = [dict(role="system", content='Prioritize the check that can distinguish the competing hypotheses. '
                     'Prefer a directly supported mechanism over a latency symptom. A missing measurement is not a negative. '
                     'Return only JSON {"check":"name"} using an exact available check.'),
                dict(role="user", content=json.dumps({"available_checks":options,**packet(case)}))]
    status, reply = completion(provider, messages)
    if isinstance(reply,dict) and set(reply) == {"check"} and reply["check"] in options:
        return dict(result, status="validated", choice=reply["check"], check=CHECKS[reply["check"]])
    return dict(result, status="rejected" if status == "connected" else status)


TOPICS = {
    "alternatives": "alternative alternatives autre autres hypotheses hypothese concurrence explications pistes",
    "contradictions": "contre contradiction contradictions contredit ecarter ecartee oppose contraire infirmer exclure",
    "logs": "journaux logs journal signatures signature log codes motifs",
    "infrastructure": "infrastructure ressources machine serveur processeur memoire",
    "resolve": "resoudre solution corriger reparer regler remede remedier retablir depanner faire agir fix resolve solve",
    "next": "ensuite apres verifie verifier controle procedure prochaine suite piste check next tester",
    "missing": "manque manquent manquant manquantes absent lacune incertitude missing",
    "timeline": "quand depuis combien temps duree heure resolu termine when duration maintenant encore actuellement retabli",
    "impact": "impact impacts affecte affectes touche touches clients client consequences consequence customer impactes risque risques utilisateurs usagers",
    "path": "dependance dependances appel appels trace traces parcours chemin path",
    "docs": "documentation source sources document documents preuve preuves reference seuil guide runbook",
    "lock": "verrou verrous blocage lock contention",
    "pool": "pool connexions acquisition fuite",
    "sql": "sql attente database bdd base",
    "why": "pourquoi cause origine raison signal diagnostic incident explique probleme panne why alerte alert erreur lenteur cpu ram disque",
}
DATABASE_TOPICS = {"sql":("relation_lock","pool_pressure"),"lock":("relation_lock",),"pool":("pool_pressure",)}


def intent(question):
    text = normalize("NFKD", question.casefold()).encode("ascii","ignore").decode()
    words = set(re.findall("[a-z]+", text))
    if words.intersection({"redemarre","supprime","execute","restart","delete","modifie","lance","arrete"}):
        return "action"
    if "pourquoi" in words and "pas" in words:
        return "contradictions"
    if words.intersection({"impact","impacts","consequences","consequence"}):
        return "impact"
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
        if case.get("inquiry") and item["service"]!=service:
            continue
        metric = item["metric"]
        if not item["breach"] and topic not in ("docs","pool","sql","why"):
            continue
        value = measurement(metric,item["observed"])
        limit = measurement(metric,item["threshold"])
        comparator = item.get("comparator")
        condition = f"alerte si {comparator} {limit}" if comparator else f"seuil : {limit}"
        lines.append(f"{item['service']} · {METRICS[metric]} : {value} ({condition}).")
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
        lines.append(f"Alerte clôturée après {elapsed} s. Cette clôture ne prouve pas qu’une correction a été appliquée.")
    elif topic == "timeline":
        lines.append("Aucun retour à la normale confirmé.")
    if topic=="path":
        upstream = [s for s in facts.get("potential_impact",{}) if s != service]
        if upstream:
            lines.append("Services potentiellement concernés : "+", ".join(upstream)+".")
        if topic == "path" and not case.get("inquiry",{}).get("agents",{}).get("dependencies"):
            lines.append("Aucun lien parent-enfant vérifié sur la requête de confirmation.")
        lines.append("Le nombre de clients touchés n’est pas mesuré.")
    if topic == "missing":
        missing = [f"{k} : {', '.join(v)}" for k,v in facts.get("missing", {}).items() if v]
        lines.append("Mesures absentes : "+" ; ".join(missing) if missing else
                     "Les règles ne signalent pas de champ manquant. Cela ne valide pas la cause profonde.")
    if topic == "why" and not case.get("inquiry") and not (db and db["mechanism"]):
        lines.append("Ces observations ne suffisent pas à confirmer la cause profonde.")
    refs.extend(s["document"] for s in facts.get("signatures",[]) if s["service"]==service)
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
    "lock":"SQL verrous verrou attentes attente transactions transaction bloquantes bloquante bloquées bloquée requêtes requête sessions session blocage contention blocages base actives longues maintiennent bloquants relationnels relationnel",
    "pool":"pool connexions connexion occupation acquisition attente attentes emprunts restitution actives libres saturation",
    "latency":"latence délais délai réponse réponses requête requêtes lentes lents appels dépendances traces trace segments rapides latences distribuées anormales percentiles dépendance",
    "errors":"HTTP erreurs erreur codes code statut requêtes réponses serveur échecs réussies accès",
    "reachability":"disponibilité port écoute serveur route santé sonde adresse réponse réponses HTTP connexion réseau configuration configuré configurée accessibilité connexions répond sondes entrantes",
    "capacity":"file profondeur attente entrées sorties arrivées traitement traitements débits débit tâches progression consommateurs",
    "visibility":"collecte couverture fraîcheur horodatage télémétrie lacunes manquantes absentes sources échantillons",
    "documentation":"documentation procédure guide version versions signatures codes correspondance",
}


def proposed_steps(provider, topic, focus, resolved, case=None, subject=None, audit=None):
    audit = audit if audit is not None else {}
    def reject(reason):
        audit["rejection"] = reason
        return "rejected",[],None

    vocabulary = OBJECTS[focus]
    context = packet(case or {})
    eligible = []
    for h in context.get("hypotheses",[]):
        if h["state"] not in ("supported","symptom"):
            continue
        if FOCUS[h["cause"]]==focus or (focus in ("cpu","ram","disk") and FOCUS[h["cause"]]=="host"):
            eligible.extend(v["ref"] for v in h["support"] if not subject or
                            case["inquiry"]["entries"][v["ref"]]["service"]==subject)
    prompt = (
        'Diagnostic en lecture seule. Réponds uniquement en JSON {"steps":["..."]}. '
        'Un contrôle en français, douze mots maximum. Commence par Comparer, Vérifier ou Examiner. '
        'Utilise les termes du sujet, sans chiffre ni commande. N’affirme aucune cause. '
        'Si recovered, comparer avant et après le pic. Si ambiguous, distinguer les pistes.'
    )
    if eligible:
        prompt += ' Ajoute une clé "ref" avec une seule référence admissible.'
    # No interpolation of case data, user text, document passages or client history.
    messages = [dict(role="system",content=prompt),dict(role="user",content=json.dumps(
        dict(intent=topic, check=focus, recovered=resolved, sujet=vocabulary,
             priorite={"cpu":"processus les plus consommateurs de CPU", "lock":"transaction bloquante",
                       "reachability":"port du serveur et réponse de la sonde"}.get(focus,focus),
             admissibles=eligible,**context),
        ensure_ascii=False))]
    if provider=="nvidia":
        if not eligible:
            audit.update(ranking_status="skipped",wording_status="local")
            return "local",[],None
        messages = [dict(role="system",content='Choose one supporting observation for the check. '
                         'Return only JSON {"check":"exact check","ref":"eligible alias"}.'),
                    dict(role="user",content=json.dumps(dict(check=focus,eligible=eligible,**context)))]
    status, reply = completion(provider, messages)
    if status != "connected":
        audit["rejection"] = status if status in ("timeout","missing_key") else "transport"
        return status, [], None
    if provider=="nvidia" and isinstance(reply,dict) and set(reply)=={"check","ref"}:
        if reply["check"]!=focus or reply["ref"] not in eligible:
            return reject("reference")
        audit.update(ranking_status="validated",wording_status="local",model_selected=True)
        return "validated",[],reply["ref"]
    if (not isinstance(reply,dict) or set(reply) not in ({"steps"},{"steps","ref"})
            or not isinstance(reply["steps"],list)):
        return reject("shape")
    steps = reply["steps"]
    if not 1 <= len(steps) <= 2:
        return reject("count")
    if ("ref" in reply or provider=="nvidia" and eligible) and reply.get("ref") not in eligible:
        return reject("reference")
    anchors = set(vocabulary.casefold().split())
    allowed = anchors.union(COMMON.split())
    validated = []
    for step in steps:
        if not isinstance(step,str) or not re.fullmatch(r"[A-Za-zÀ-ÿœŒ’' ,\-]{8,160}\.?",step):
            return reject("shape")
        words = re.findall(r"[a-zà-ÿœ]+",step.casefold())
        if (len(words) < 3 or words[0] not in VERBS.casefold().split()
                or not anchors.intersection(words) or not allowed.issuperset(words[1:])):
            return reject("vocabulary")
        validated.append(step.rstrip(". ")+".")
    return "validated", list(dict.fromkeys(validated)), reply.get("ref")


def recovery(case, focus):
    facts = case["evidence"]
    if case.get("resolved") is not None:
        record = case.get("recovery",{})
        opened = datetime.fromtimestamp(case["opened"]).strftime("%H:%M:%S")
        closed = datetime.fromtimestamp(case["resolved"]).strftime("%H:%M:%S")
        note = f"Pour étudier une récidive, comparer les relevés de {case['service']} à {opened} et à {closed}."
        if record.get("observed") is not None and case["app"]=="host":
            note += f" Dernière mesure à la clôture : {record['observed']:g} %."
        return note
    text = verification(case)
    db = facts.get("database") or {}
    if focus=="lock" and db.get("mechanism")=="relation_lock":
        text += (f" Pour tester l’hypothèse du verrou, mesurer l’attente sur trois requêtes comparables "
                 f"et la comparer au seuil de {db['limit_ms']:g} ms.")
    return text


def contextualize(case, question, topic):
    """Resolve follow-ups against this case's previous focus, never another dialog."""
    turns = case.get("conversation",[])
    last = turns[-1] if turns else {}
    inquiry = case.get("inquiry",{})
    text = normalize("NFKD",question.casefold()).encode("ascii","ignore").decode()
    explicit = re.findall(r"\bE\d+\b",question.upper())
    subject = next((h["service"] for h in inquiry.get("candidates",[])
                    if re.search(rf"\b{re.escape(h['service'])}\b",text)),None)
    if topic=="action":
        return topic,None,[]
    if explicit:
        return "reference",None,list(dict.fromkeys(explicit))
    if topic=="unknown" and subject:
        topic = "why"
    if turns and re.search(r"\b(precise|details|developpe|lui|elle|celui|celle|cela|ca|encore|detaille)\b",text):
        subject = subject or last.get("subject")
        if topic=="unknown":
            topic = "why" if subject or last["topic"]=="reference" else last["topic"]
    if turns and topic=="docs" and not subject:
        return topic,last.get("subject"),last.get("references",[])
    if topic in ("next","resolve","contradictions") and not subject:
        subject = last.get("subject")
    return topic,subject,[]


def explain(case,topic,subject,selected):
    inquiry = case["inquiry"]
    entries = inquiry["entries"]
    candidates = [h for h in inquiry["candidates"] if not subject or h["service"]==subject]
    if topic=="reference":
        if any(ref not in entries for ref in selected):
            return "Référence absente de cette enquête.",[]
        return "\n".join(f"[{ref}] {entries[ref]['service']} · {entries[ref]['text']}" for ref in selected),selected
    if topic=="docs":
        citations = case["evidence"].get("citations",{})
        def relevant(ref):
            entry = entries.get(ref,{})
            return ((not subject or entry.get("service")==subject)
                    and any(key in citations for key in entry.get("documents",[])))
        refs = [ref for ref in selected if relevant(ref)]
        refs = refs or [ref for ref in inquiry["agents"]["documents"] if relevant(ref)]
        return ("Sources du dossier : "+", ".join(refs) if refs else "Aucun passage documentaire lié."),refs
    if topic in ("logs","infrastructure","path"):
        agent = "dependencies" if topic=="path" else topic
        refs = inquiry["agents"][agent]
        if not refs:
            return {"logs":"Aucun journal exploitable à la confirmation.",
                    "infrastructure":"Aucune mesure d’infrastructure attribuable à ce service. La charge du poste ne suffit pas.",
                    "path":"Aucun appel enfant vérifié pour cette requête."}[topic],[]
        return "\n".join(f"[{ref}] {entries[ref]['text']}" for ref in refs),refs
    if topic in ("alternatives","contradictions","missing") or subject and topic=="why":
        if topic=="contradictions":
            candidates = [h for h in candidates if h["against"] or h["state"]=="unlinked"]
            if not candidates:
                return "Aucun contre-indice mesuré pour cette sélection. Une mesure absente ne réfute pas une hypothèse.",[]
        if topic=="missing":
            candidates = [h for h in candidates if h["missing"]]
        if candidates:
            return comparison(inquiry,candidates)
    if topic in DATABASE_TOPICS:
        related = [h for h in candidates if h["cause"] in DATABASE_TOPICS[topic]]
        if related:
            return comparison(inquiry,related)
    if topic in ("resolve","why","next"):
        refs = [r for h in candidates[:3] if linked(case,h) for r in references(h)]
        lines = [finding(inquiry)]
        if candidates and candidates[0]["path"]:
            for ref in candidates[0]["path"]+candidates[0]["support"]:
                lines.append(f"[{ref}] {entries[ref]['text']}")
        if inquiry["verdict"]=="ambiguous":
            compared,more = comparison(inquiry,[h for h in candidates if h["state"]=="supported"])
            lines.append(compared)
            refs.extend(more)
        return "\n".join(lines),list(dict.fromkeys(refs))
    return "",[]


def _answer(case, question, provider, previous):
    topic = intent(question)
    topic, subject, selected = contextualize(case,question,topic)
    if topic=="impact":
        return answer_impact(case,provider,completion)
    turns = case.get("conversation",[])
    if turns:
        previous = next((t["check"] for t in reversed(turns) if t.get("check")),None)
    result = dict(provider=provider, status="local", authority=False, topic=topic, sources=[], steps=[],
                  subject=subject,references=[])
    if topic == "action":
        return dict(result,text="Cette console ne peut pas exécuter d’action. Demandez « Que vérifier avant d’intervenir ? ».")
    if topic == "unknown":
        return dict(result,text=f"Sur {case['service']}, voulez-vous comprendre l’alerte « {REASONS.get(case['reason'],case['reason'])} » "
                                "ou vérifier comment rétablir le service ?")
    text, sources = observations(case,topic)
    inquiry = case.get("inquiry")
    if inquiry:
        detail, refs = explain(case,topic,subject,selected)
        result["references"] = refs
        if detail:
            if topic in ("resolve","why","next") and not (topic=="why" and subject):
                text += "\n"+detail
            else:
                text = detail
                sources = []
        citations = case["evidence"].get("citations",{})
        documents = dict.fromkeys(key for ref in refs for key in inquiry["entries"][ref]["documents"])
        known = {s["ref"] for s in sources}
        sources.extend(dict(ref=k,**citations[k]) for k in documents if k in citations and k not in known)
    result.update(text=text,sources=sources)
    if topic in ("docs","timeline","reference") or (topic in ("logs","infrastructure","path","contradictions") and not result["references"]):
        return result
    choices = analysis(case)["choices"]
    if inquiry:
        options = [h for h in inquiry["candidates"] if not subject or h["service"]==subject]
        if subject:
            choices = list(dict.fromkeys(FOCUS[h["cause"]] for h in options if h["state"] in ("symptom","supported"))) or ["visibility"]
        if topic=="missing":
            choices = ["visibility"]
        if topic=="logs" and "documentation" in choices:
            choices = ["documentation"]
        if topic in ("alternatives","contradictions") and any(h["against"] or h["missing"] for h in options):
            choices = ["visibility"]
        if topic in DATABASE_TOPICS:
            relevant = [h for h in options if h["cause"] in DATABASE_TOPICS[topic] and h["state"]=="supported"]
            if not relevant:
                return result
            choices = [FOCUS[h["cause"]] for h in relevant]
    if topic == "next" and previous in choices and len(choices) > 1:
        choices.remove(previous)
    check = topic if topic in choices else choices[0]
    if inquiry and not subject:
        result["subject"] = next((h["service"] for h in options if FOCUS[h["cause"]]==check),None)
    focus = check
    if check == "host" and case["app"] == "host" and case["service"] in ("cpu","ram","disk"):
        focus = case["service"]
    status, steps, citation = "local", [], None
    if provider != "off":
        started = monotonic()
        status, steps, citation = proposed_steps(provider,topic,focus,case.get("resolved") is not None,case,
                                                result["subject"],result)
        result["elapsed_ms"] = round(1000*(monotonic()-started))
        result.setdefault("ranking_status",status if provider=="nvidia" and not steps else "skipped")
        result.setdefault("wording_status","validated" if steps else "local")
    if citation:
        result["references"] = list(dict.fromkeys([citation,*result["references"]]))
        result["anchor"] = citation
    origin = "model"
    if not steps:
        specific = recommend_local(inquiry,check) if inquiry and (status in ("local","validated") or check=="visibility") else None
        steps = [specific or CHECKS[check]]
        origin = "rules" if specific else "catalogue"
    result.update(check=check,status=status,steps=steps,origins={"steps":origin})
    if topic in ("resolve","next"):
        result["recovery"] = recovery(case,focus)
    result["facts"] = text
    result["text"] = "\n".join([text,*steps,result.get("recovery","")]).strip()
    return result


def answer(case, question, provider="off", previous=None):
    reply = _answer(case,question,provider,previous)
    origins = reply.setdefault("origins",{})
    origins["facts"] = "rules"
    if reply.get("interpretation"):
        origins["interpretation"] = "model"
        origins["verification"] = "model"
    if reply.get("recovery"):
        origins["recovery"] = "rules"
    if reply["topic"] in ("resolve","next","docs"):
        matches = procedures(case,reply.get("subject"))
        if matches:
            origins["procedures"] = "probe" if case.get("probe") else "document"
            reply["procedures"] = matches
            for match in matches:
                if match["ref"] not in reply["references"]:
                    reply["references"].append(match["ref"])
                if not any(s["ref"]==match["key"] for s in reply["sources"]):
                    reply["sources"].append(dict(ref=match["key"],**case["evidence"]["citations"][match["key"]]))
    if reply["sources"]:
        origins["sources"] = "probe" if case.get("probe") else "document"
    return reply
