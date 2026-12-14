"""Compare cited alternatives locally. Only fixed categories and aliases leave this module."""

from .agents import CAUSES, FOCUS, METRICS


STATES = {"supported":"Étayée", "symptom":"Symptôme", "opposed":"Contredite",
          "incomplete":"Incomplète", "unlinked":"Lien non vérifié"}
VERDICTS = {
    "ambiguous":"Les observations sont en concurrence. Aucune cause unique ne peut être retenue.",
    "symptom":"Le symptôme est confirmé. Aucun mécanisme n’est suffisamment étayé.",
    "insufficient":"Les observations ne suffisent pas à localiser le problème.",
}


def references(h):
    return list(dict.fromkeys(h["path"]+h["support"]+h["against"]))


def finding(inquiry):
    if inquiry["verdict"] in VERDICTS:
        return VERDICTS[inquiry["verdict"]]
    first = inquiry["candidates"][0]
    refs = ", ".join(references(first))
    target = "Machine locale" if inquiry["host"] else first["service"]
    return f"{target} · {first['title']} [{refs}]. Le déclencheur initial reste à vérifier."


def comparison(inquiry, candidates):
    lines, refs = [], []
    for h in candidates[:8]:
        lines.append(f"{STATES[h['state']]} · {h['title']} · {h['service']}")
        for field, label in (("path","Lien"),("support","Indice"),("against","Contre-indice")):
            for ref in h[field]:
                if ref not in refs:
                    refs.append(ref)
                    lines.append(f"{label} [{ref}] : {inquiry['entries'][ref]['text']}")
        if h["missing"]:
            lines.append("À mesurer : "+", ".join(h["missing"]))
        if h["state"]=="unlinked":
            lines.append("Aucun segment enfant concordant sur cette requête.")
    return "\n".join(lines), refs


def recommend_local(inquiry, check):
    candidates = inquiry["candidates"]
    if not candidates:
        return None
    if inquiry["verdict"]=="ambiguous":
        possible = {x["cause"] for x in candidates if x["state"]=="supported"}
        compared = [h for h in candidates if h["state"] in ("supported","opposed") and h["cause"] in possible]
        parts = [f"{h['title']} ({h['service']}) [{', '.join(references(h))}]" for h in compared[:3]]
        return "Comparer le début de chaque écart sur la même fenêtre : "+" ; ".join(parts)+"."
    if check=="visibility":
        missing = [f"{h['service']} : {', '.join(h['missing'])}" for h in candidates if h["missing"]]
        if missing:
            return "Compléter les mesures simultanées avant de conclure · "+" ; ".join(missing[:3])+"."
        contrary = next((h for h in candidates if h["against"] and h["state"]=="opposed"),None)
        if contrary:
            ref = contrary["against"][0]
            return (f"Sur {contrary['service']}, comparer le relevé [{ref}] aux instants qui précèdent le signal. "
                    f"Vérifier si la piste « {contrary['title']} » reste contredite sur toute la période.")
    h = next((h for h in candidates if FOCUS[h["cause"]]==check and h["state"] in ("supported","symptom")),None)
    if not h:
        return None
    evidence = [inquiry["entries"][r]["text"]+f" [{r}]" for r in h["support"]]
    link = " / ".join(inquiry["entries"][r]["text"].split(" · ")[0] for r in h["path"])
    context = link or h["service"]
    if check=="lock":
        task = "Identifier la transaction bloquante puis comparer sa durée aux requêtes lentes"
    elif check=="pool":
        task = "Comparer les temps d’acquisition et les restitutions pendant la hausse d’occupation"
    elif check=="latency" and inquiry["agents"]["dependencies"]:
        task = "Comparer le temps de chaque segment à la durée totale de la requête"
    elif check=="documentation":
        task = "Vérifier la procédure liée au code et sa version"
    else:
        task = "Comparer les mesures à une période saine de charge comparable"
    return f"{context} · {task}. Point de départ : "+" ; ".join(evidence)+"."


def diagnostic_plan(inquiry):
    """Compose a local check, a counter-test and a success criterion from this case."""
    if inquiry["verdict"] in ("ambiguous","insufficient"):
        return None
    primary = inquiry["candidates"][0]
    entries = inquiry["entries"]
    support = primary["support"]
    if not support:
        return None
    subject = "Machine locale" if inquiry["host"] else primary["service"]
    paths = [entries[r]["text"].split(" · ")[0] for r in primary["path"]]
    subject = " / ".join(paths) or subject
    baseline = " ; ".join(f"{entries[r]['text']} [{r}]" for r in support)
    against = next((h for h in inquiry["candidates"] if h["state"]=="opposed" and
                    h["service"]==primary["service"] and h["against"]),None)
    procedures = [r for r,e in entries.items() if e["service"]==primary["service"] and e["signal"]=="procedure"]
    plan = f"{subject} · {primary['title']}. Comparer les prochaines observations à la confirmation : {baseline}."
    if against:
        plan += f" Recontrôler la piste contredite « {against['title']} » [{against['against'][0]}]."
    if procedures:
        plan += f" Consulter la procédure {entries[procedures[0]]['text']} [{procedures[0]}]."
    return plan


def packet(case):
    """Do not serialize any user-controlled string, even a log code or node name."""
    inquiry = case.get("inquiry")
    if not inquiry:
        return {}
    aliases = {}
    hypotheses = []
    for h in inquiry["candidates"][:8]:
        if h["cause"] not in CAUSES or h["state"] not in STATES:
            continue
        alias = aliases.setdefault(h["service"],f"S{len(aliases)+1}")
        def signals(keys):
            return [dict(ref=r,metric=inquiry["entries"][r]["signal"]) for r in keys
                    if r.startswith("E") and r[1:].isdigit() and inquiry["entries"][r]["signal"] in
                    {*METRICS,"http","signature","ram","disk"}]
        hypotheses.append(dict(node=alias,cause=h["cause"],state=h["state"],
                               downstream=bool(h["path"]),support=signals(h["support"]),
                               contrary=signals(h["against"]),missing=bool(h["missing"])))
    return dict(hypotheses=hypotheses,ambiguous=inquiry["verdict"]=="ambiguous")
