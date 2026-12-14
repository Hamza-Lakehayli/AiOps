"""Local incident triage and prevention review. Nothing here executes a plan."""

from .investigate import CHECKS, analysis, observations, proposed_steps, recommend


PLANS = {
    "cpu": ("Décaler les traitements concurrents si leurs pics se chevauchent.",
            "Réduire la concurrence CPU", "Traitements différés"),
    "ram": ("Limiter la concurrence des traitements les plus consommateurs de mémoire.",
            "Conserver une marge de mémoire", "Débit réduit"),
    "disk": ("Préparer un archivage des fichiers éligibles selon la politique de rétention.",
             "Retrouver de la capacité", "Accès aux archives plus lent"),
    "lock": ("Étudier des transactions plus courtes sur le chemin bloquant après identification du détenteur.",
             "Réduire la durée des verrous", "Atomicité à revalider"),
    "pool": ("Aligner la concurrence des requêtes sur la capacité vérifiée du pool.",
             "Limiter l’attente d’acquisition", "Mise en attente en amont"),
    "capacity": ("Répartir les arrivées entre les fenêtres de traitement disponibles.",
                 "Éviter l’accumulation de tâches", "Retard des tâches reportées"),
    "latency": ("Préparer un test de charge limité sur le parcours lent avant de modifier sa capacité.",
                "Identifier le seuil de dégradation", "Charge supplémentaire en environnement de test"),
    "reachability": ("Prévoir un contrôle de disponibilité avant la mise en service de la prochaine version.",
                     "Détecter une route indisponible avant ouverture", "Déploiement retardé"),
    "errors": ("Ajouter un contrôle des erreurs HTTP à la validation de la prochaine livraison.",
               "Détecter une régression avant diffusion", "Livraison retardée"),
}
FIELDS = {"cpu_ratio":"cpu","duration_ms":"latency","db_used":"pool","db_wait_ms":"pool",
          "queue_depth":"capacity","oldest_age_s":"capacity"}


def proposal(kind, now, verification):
    kind = FIELDS.get(kind,kind)
    if kind not in PLANS:
        return None
    plan, benefit, risk = PLANS[kind]
    return dict(kind=kind, plan=plan, benefit=benefit, risk=risk, verification=verification,
                created=now, state="pending", authority=False)


def expire(item, now):
    review = item.get("proposal")
    if review and review["state"] == "pending":
        review.update(state="expired",closed=now)


def triage(case, provider):
    """Compute the report immediately; the optional advisor only reorders checks."""
    facts = case["evidence"]
    checks = analysis(case)["choices"]
    supported = [h for h in facts.get("hypotheses",[]) if h["status"] == "supported"]
    supported.sort(key=lambda h:(h["cause"] in ("timeout","latency_p95","error_rate"),-len(h["support"])))
    ranking = [dict(service=h["service"],cause=h["cause"]) for h in supported]
    if facts.get("database",{}).get("mechanism") == "relation_lock":
        ranking.insert(0,dict(service=case["service"],cause="relation_lock"))
    report, _ = observations(case,"why")
    active = case["resolved"] is None
    case["investigation"] = dict(summary=report, ranking=ranking, checks=checks, first=CHECKS[checks[0]],
                                 provider=provider, status="pending" if active and provider!="off"
                                 else "local", authority=False)
    if active:
        kind = case["service"] if case["app"]=="host" else checks[0]
        if kind == "host":
            kind = "cpu"
        target = ("Trois relevés sous le seuil du poste." if case["app"]=="host" else
                  "Trois observations consécutives dans les limites du service.")
        case["proposal"] = proposal(kind,case["opened"],target)


def prioritize(case):
    report = case["investigation"]
    try:
        checks = list(report["checks"])
        provider = report["provider"]
        if provider == "off":
            return dict(report,status="local")
        if len(checks)>1:
            choice = recommend(case,provider)
            if choice["status"] != "validated":
                return dict(report,status=choice["status"])
            checks.remove(choice["choice"])
            checks.insert(0,choice["choice"])
        focus = checks[0]
        if focus == "host" and case["app"]=="host" and case["service"] in ("cpu","ram","disk"):
            focus = case["service"]
        status, steps = proposed_steps(provider,"resolve",focus,False)
        return dict(report,checks=checks,first=" ".join(steps) or CHECKS[checks[0]],status=status)
    except Exception:
        # A disconnected advisor must not take down the collector or retry forever.
        return dict(report,status="unavailable")
