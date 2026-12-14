"""Local, citation-bound follow-ups. Never put questions or corrections in an LLM prompt."""

import re
from unicodedata import normalize

from ops82.report import TITLES

TOPICS = {
    "next": "verifier |verification|faire |prochaine|next|solution|resoudre|corriger|agir |action",
    "docs": "document|procedure|source|guide|runbook|passage",
    "history": "similair|precedent|historique|history|similar",
    "timeline": "quand|chronolog|deploiement|changement|when|timeline|deploy",
    "missing": "manqu|inconnu|missing|incert|unknown|limite|fiable|confiance",
    "alternative": "autre|alternativ|hypothes|contre|contradic|other|ecartee",
    "pool": "pool|connexion|sql|base de donnees|database",
    "cpu": "cpu|processeur|processor",
    "worker": "file|debit|arrivee|worker|tache|queue|backlog|traitement",
    "impact": "impact|client|combien|requete|baseline|reference|normal|customer|how many",
    "path": "chemin|trace|parcours|paiement|service|payment|path|segment",
    "why": "pourquoi|cause|diagnostic|preuve|why|evidence|origine|expli",
}
PREDICATES = {
    "path_visible":"Visibilité des services du parcours",
    "matched_slow_requests":"Couverture des requêtes lentes",
    "gateway_dominates":"Durée dominée par la passerelle",
    "orders_dominates":"Durée dominée par les commandes",
    "payments_dominates":"Durée dominée par les paiements",
    "saturated_and_waiting":"Connexions saturées et attente élevée",
    "sustained_high_cpu":"Utilisation CPU durablement élevée",
    "error_sample":"Échantillon d’erreurs suffisant",
    "gateway_failure_dominates":"Erreurs concentrées à la passerelle",
    "order_failure_dominates":"Erreurs concentrées dans les commandes",
    "payment_failure_dominates":"Erreurs concentrées dans les paiements",
    "overdue_and_growing":"File en retard et en croissance",
    "baseline_available":"Débit de référence disponible",
    "arrivals_above_baseline":"Hausse des arrivées d’au moins 40 %",
    "throughput_below_baseline":"Baisse du débit d’au moins 25 %",
}


def number(value, digits=1):
    return f"{value:.{digits}f}".replace(".", ",")


def answer(report, text, previous=None):
    query = normalize("NFKD", text.lower()).encode("ascii", "ignore").decode().strip(" ?!.")+" "
    topic = next((k for k,pattern in TOPICS.items() if re.search(pattern, query)), None)
    if topic is None and previous in TOPICS and query.strip() in ("et alors", "details", "precise", "explique"):
        topic = previous
    if re.search(r"\b(redemarre|execute|supprime|modifie|restart|delete|run)\b", query):
        topic = None
    facts = {f["code"]:f for f in report["observations"]}
    family = report["impact"]["code"]
    refs = []

    def fact(code):
        item = facts[code]
        refs.append(item["id"])
        return item["value"]

    def response(message):
        return dict(text=message, references=list(dict.fromkeys(refs)), topic=topic, authority=False)

    if topic == "next":
        refs.extend(report["follow_up"]["references"])
        return response(report["follow_up"]["next_check"])
    if topic == "docs":
        hits = report["documentation"].get("hits", [])
        if not hits:
            return response("Aucun passage approuvé et compatible n’est disponible pour cette enquête.")
        selected = next((h for h in hits if h["citation"] == report.get("passage")), hits[0])
        refs.append(selected["citation"])
        return response(f'Dans {selected["file"]} : {selected["text"]}')
    if topic == "history":
        prior = report["knowledge"].get("incidents", [])
        refs.extend(r["ref"] for r in prior)
        return response(f"{len(prior)} précédent(s) compatible(s) dans ce dossier. Une résolution passée "
                        "ne démontre pas la cause actuelle." if prior else "Aucun précédent compatible dans ce dossier.")
    if topic == "timeline":
        refs.extend(t["reference"] for t in report["timeline"])
        onset = next(t["at"] for t in report["timeline"] if t["event"] == "onset")
        changes = fact("recent_changes")
        return response(f"Le dépassement commence {report['cutoff']-onset:g} s avant la confirmation. "
                        f"{len(changes)} changement(s) enregistré(s) dans la chronologie. "
                        "La proximité temporelle ne prouve pas une régression.")
    if topic == "impact":
        impact = fact(family)
        if family == "checkout_latency":
            before = fact("baseline_paths")["p95_ms"]
            comparison = f" contre {number(before)} ms en référence" if before is not None else ""
            return response(f"Le P95 atteint {number(impact['value'])} ms{comparison}, sur "
                            f"{impact['count']} réponses réussies. Ce n’est pas un nombre de clients distincts.")
        return response(f"{number(impact['value']*100)} % de {'retards' if family == 'fulfilment_delay' else 'réponses en erreur'} "
                        f"sur {impact['count']} observations à la confirmation.")
    if topic in ("pool", "cpu"):
        code = "db_pool" if topic == "pool" else "cpu_ratio"
        item = fact(code) if code in facts else None
        if item is None:
            return response("Cette mesure est absente. La concurrence HTTP ne mesure ni l’utilisation CPU "
                            "ni les connexions SQL occupées.")
        if code == "cpu_ratio":
            return response(f"CPU médian : {number(100*item)} %. Le seuil du laboratoire est de 90 %. "
                            "Cette mesure seule ne prouve pas l’origine de la latence.")
        return response(f"Sur {item['samples']} mesures, occupation médiane de {number(item['utilization']*100)} % "
                        f"et attente médiane de {number(item['wait_ms'])} ms. Une fuite n’est pas établie.")
    if topic == "worker" or topic == "path" and family == "fulfilment_delay":
        if "current_worker" not in facts:
            return response("Cette enquête ne contient pas de mesure de file de traitement.")
        now = fact("current_worker")
        if any(now[key] is None for key in ("arrivals", "completions", "depth")):
            return response("Les mesures de file sont incomplètes. Vérifier la collecte du consommateur.")
        return response(f"{now['depth']:g} tâches en attente. La file reçoit {number(now['arrivals'], 2)} tâches/s "
                        f"et en termine {number(now['completions'], 2)}/s. Le traitement est asynchrone.")
    if topic == "path":
        paths = fact("paths")
        counts = paths["counts"]
        if family == "checkout_errors":
            return response(f"{counts.get('errors', 0)} erreurs à l’entrée, dont "
                            f"{counts.get('order_errors', 0)} avec erreur liée côté commandes. "
                            "Un segment absent peut aussi indiquer une perte de télémétrie.")
        linked = counts.get("matched_slow", 0)
        if not linked:
            return response("Aucune requête lente ne possède une chaîne complète et exploitable.")
        return response(f"{linked} requêtes lentes suivies de la passerelle aux paiements via les commandes. "
                        f"Part médiane des paiements : {number(paths['median_shares']['payments']*100)} %.")
    if topic in ("alternative", "missing", "why"):
        candidates = report["alternatives"]
        if topic == "why" and previous in ("cpu", "pool") and query.strip() in ("pourquoi", "why"):
            focus = "payment_"+previous
        else:
            focus = report["immediate"]
        lines = []
        if topic == "alternative":
            for item in candidates:
                if item["code"] == focus:
                    continue
                contrary = next((t for t in item["tests"] if t["result"] == "contradiction"), None)
                missing = next((t for t in item["tests"] if t["result"] == "missing"), None)
                test = contrary or missing or item["tests"][-1]
                status = {"support":"indice favorable", "missing":"mesure manquante", "contradiction":"indice contraire"}[test["result"]]
                lines.append(f"{TITLES[item['code']]} : {status} ({PREDICATES[test['predicate']]}).")
                refs.append(test["reference"])
            return response("\n".join(lines) or "Aucune autre hypothèse disponible.")
        for item in candidates:
            if topic == "why" and focus != "unknown" and item["code"] != focus:
                continue
            for test in item["tests"]:
                if topic == "missing" and test["result"] != "missing":
                    continue
                label = {"support":"Observé", "missing":"À vérifier", "contradiction":"Non confirmé"}[test["result"]]
                line = f'{label} : {PREDICATES[test["predicate"]]}'
                if line not in lines:
                    lines.append(line)
                    refs.append(test["reference"])
        if topic == "missing":
            return response(("\n".join(lines)+"\n" if lines else "")+"Le déclencheur sous-jacent reste à établir.")
        return response(TITLES[focus]+"\n"+"\n".join(lines))
    return response("Je peux expliquer le diagnostic, les traces, l’impact, les mesures manquantes, les sources "
                    "ou la prochaine vérification de cette enquête. Je n’exécute aucune action.")
