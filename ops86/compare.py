"""Local comparisons: an evidence alias is meaningful only inside one case."""

import json
import re
from time import monotonic
from unicodedata import normalize

from .guidance import cited_case
from .investigate import answer, completion, intent


def _topic(question):
    kind = intent(question)
    text = normalize("NFKD",question.casefold()).encode("ascii","ignore").decode()
    if kind=="action" or re.search(r"\b(redemarrer|supprimer|executer|arreter|approuver)\b",text):
        return "action"
    if re.search(r"\b[A-E]\s*:\s*E\d+\b",question.upper()):
        return "reference"
    if re.search(r"\bE\d+\b",question.upper()):
        return "alias"
    if re.search(r"\b(premier|priorite|prioritaire|prioriser)\b",text):
        return "priority"
    if re.search(r"\b(lie[es]*|lien|commun|ensemble|related)\b",text):
        return "links"
    if kind in ("impact","contradictions","next","resolve","why","missing","alternatives"):
        return kind
    return "why" if "compar" in text else "unknown"


def _edge(parent, child):
    a,b = parent["evidence"],child["evidence"]
    if (parent["app"]!=child["app"] or not a.get("namespace") or a["namespace"]!=b.get("namespace")
            or not parent.get("trace") or parent["trace"]!=child.get("trace")
            or not a.get("trigger") or not b.get("trigger")):
        return None
    for ref,entry in parent["inquiry"]["entries"].items():
        if (entry["signal"]=="span" and entry["agent"]=="dependencies"
                and entry["service"]==child["service"] and entry["source"]==[a["trigger"],b["trigger"]]):
            return ref


def compare(snapshots, question):
    if not 2<=len(snapshots)<=5 or len({s["id"] for s in snapshots})!=len(snapshots):
        raise ValueError("Sélection invalide.")
    cases = [cited_case({k:v for k,v in c.items() if k!="conversation"}) for c in snapshots]
    topic = _topic(question)
    result = dict(topic=topic,cases=[],links=[],differences=[],unknowns=[],priority=None,
                  authority=False,status="local",wording_status="local")
    replies = {"action":"Aucune action groupée n’est autorisée.",
               "alias":"Précisez le dossier de la référence, par exemple A:E2.",
               "unknown":"Voulez-vous comparer les causes, les impacts ou les priorités ?"}
    if topic in replies:
        return dict(result,synthesis=replies[topic])
    requested = re.findall(r"\b([A-E])\s*:\s*(E\d+)\b",question.upper())
    aliases = "ABCDE"[:len(cases)]
    if any(a not in aliases or r not in cases[aliases.index(a)]["inquiry"]["entries"] for a,r in requested):
        return dict(result,synthesis="Référence absente de ce dossier.")
    queries = {"impact":"Quel impact ?","next":"Que vérifier ?","resolve":"Comment résoudre ?",
               "contradictions":"Contre-indices ?","missing":"Que manque-t-il ?","alternatives":"Autres hypothèses ?"}
    for alias,c in zip(aliases,cases):
        refs = [r for a,r in requested if a==alias]
        if requested and not refs:
            continue
        reply = answer(c," ".join(refs) if refs else queries.get(topic,"Pourquoi ?"),"off")
        record = dict(id=c["id"],alias=alias,service=c["service"],at=c["opened"],resolved=c["resolved"],
                      verdict=c["inquiry"]["verdict"],facts=reply.get("facts",reply["text"]),
                      steps=reply["steps"] if topic in ("resolve","next") else [],references=[])
        for ref in reply["references"]:
            entry = c["inquiry"]["entries"][ref]
            record["references"].append(dict(id=c["id"],ref=ref,text=entry["text"]))
            if entry["signal"]=="relation_lock":
                result["unknowns"].append(f"{alias} : transaction bloquante non identifiée.")
        if record["verdict"]=="ambiguous":
            result["unknowns"].append(f"{alias} : plusieurs mécanismes possibles.")
        result["cases"].append(record)
    if requested:
        return dict(result,synthesis="Références des dossiers indiqués uniquement.")
    for i,parent in enumerate(cases):
        for j,child in enumerate(cases):
            if i==j:
                continue
            ref = _edge(parent,child)
            if ref:
                result["links"].append(dict(parent=aliases[i],child=aliases[j],id=parent["id"],ref=ref,
                                            text=parent["inquiry"]["entries"][ref]["text"]))
    linked = {edge[k] for edge in result["links"] for k in ("parent","child")}
    for row in result["cases"]:
        if row["alias"] not in linked:
            result["differences"].append(f"{row['alias']} · {row['service']} : lien non établi avec les autres dossiers.")
    order = sorted(range(len(cases)),key=lambda i:(
        cases[i]["resolved"] is not None,cases[i]["inquiry"]["verdict"]!="supported",
        (cases[i].get("onset") or {}).get("at",cases[i]["opened"])))
    result["priority"] = aliases[order[0]]
    summary = " ".join(f"Appel vérifié {e['parent']} → {e['child']} : {e['text']} [{e['parent']} · {e['ref']}]."
                       for e in result["links"]) or "Aucun lien direct établi entre les dossiers."
    if topic=="priority":
        summary = f"Examiner {result['priority']} en premier : état actif, mécanisme étayé puis ancienneté. Ce tri ne mesure pas l’impact."
    elif topic=="impact":
        summary = "Les observations sont propres à chaque dossier. Aucun total de clients touchés n’est établi."
    elif topic in ("next","resolve"):
        summary = "Vérifier séparément les indices ci-dessous avant d’intervenir."
    elif topic!="links":
        summary = " ".join(f"{r['alias']} : {r['facts'].splitlines()[0]}" for r in result["cases"])
    return dict(result,synthesis=summary)


def assist(result, provider, capacity):
    """At most one selection; only temporary aliases and fixed enums go on the wire."""
    if provider=="off" or result["topic"] not in ("priority","next","resolve") or not result["cases"]:
        return result
    options = {c["alias"]:dict(active=c["resolved"] is None,verdict=c["verdict"])
               for c in result["cases"] if c["verdict"] in ("supported","symptom","ambiguous","insufficient")}
    result.update(provider=provider,ranking_status="busy",status="busy")
    if not options or not capacity.acquire(blocking=False):
        return result
    try:
        started = monotonic()
        status,reply = completion(provider,[
            dict(role="system",content='Choose one case to check first. Prefer active, then supported. JSON {"alias":"A"} only.'),
            dict(role="user",content=json.dumps(options))])
        result["elapsed_ms"] = round(1000*(monotonic()-started))
    finally:
        capacity.release()
    if status=="connected":
        status = "rejected"
        if isinstance(reply,dict) and set(reply)=={"alias"} and reply["alias"] in list(options):
            choice = reply["alias"]
            best = options[result["priority"]]
            if (options[choice]["active"]==best["active"] and
                    (best["verdict"]!="supported" or options[choice]["verdict"]=="supported")):
                status = "validated"
                result.update(priority=choice,model_selected=True,
                              synthesis=f"Examiner {choice} en premier. Priorité de diagnostic, sans estimation d’impact.")
    result.update(status=status,ranking_status=status)
    return result
