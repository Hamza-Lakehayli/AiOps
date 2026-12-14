"""Local incident triage and prevention review. Nothing here executes a plan."""

from time import monotonic

from ops88.reasoning import diagnostic_plan, finding, recommend_local
from .guidance import verification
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
                origin="catalogue",created=now, state="pending", authority=False)


def expire(item, now):
    review = item.get("proposal")
    if review and review["state"] == "pending":
        review.update(state="expired",closed=now)


def triage(case, provider):
    """Compute the report and proposal before any optional model suggestion."""
    inquiry = case["inquiry"]
    checks = analysis(case)["choices"]
    supported = [h for h in inquiry["candidates"] if h["state"] in ("supported","symptom")]
    ranking = [dict(service=h["service"],cause=h["cause"]) for h in supported]
    report, _ = observations(case,"why")
    active = case["resolved"] is None
    specific = recommend_local(inquiry,checks[0])
    first = specific or CHECKS[checks[0]]
    case["investigation"] = dict(summary=report, ranking=ranking, checks=checks,
                                 specialists={k:len(v) for k,v in inquiry["agents"].items()},
                                 finding=finding(inquiry),verdict=inquiry["verdict"],
                                 first=first,advice=[dict(origin="rules" if specific else "catalogue",text=first)],
                                 provider=provider, status="pending" if active and provider!="off"
                                 else "local", authority=False)
    if active and inquiry["verdict"] not in ("ambiguous","insufficient"):
        kind = case["service"] if case["app"]=="host" else checks[0]
        if supported and supported[0]["service"]!=case["service"]:
            # The dependency owner must verify the mechanism. Do not issue a
            # downstream action against the calling service.
            kind = "latency" if "latency" in checks else None
        if kind == "host":
            kind = "cpu"
        case["proposal"] = proposal(kind,case["opened"],verification(case))
        if case["proposal"]:
            case["proposal"]["basis"] = diagnostic_plan(inquiry)


def prioritize(case):
    report = case["investigation"]
    started = monotonic()
    checks = list(report["checks"])
    provider = report["provider"]
    ranking = "skipped"
    wording = "local"
    steps, ref = [], None
    try:
        if provider!="off" and len(checks)>1:
            choice = recommend(case,provider)
            ranking = choice["status"]
            if ranking=="validated":
                checks.remove(choice["choice"])
                checks.insert(0,choice["choice"])
        if provider=="local" and ranking in ("skipped","validated"):
            focus = case["service"] if checks[0]=="host" and case["app"]=="host" else checks[0]
            wording, steps, ref = proposed_steps(provider,"resolve",focus,False,case)
    except Exception:
        # A disconnected advisor must not take down the collector or retry forever.
        if ranking=="skipped" and len(checks)>1:
            ranking = "unavailable"
        else:
            wording = "unavailable"
    specific = recommend_local(case["inquiry"],checks[0])
    advice = [dict(origin="rules" if specific else "catalogue",text=specific or CHECKS[checks[0]])]
    if steps:
        advice.append(dict(origin="model",provider=provider,ref=ref,text=" ".join(steps)))
    first = " ".join((f"[{a['ref']}] " if a.get("ref") else "")+a["text"] for a in advice)
    status = ranking if wording=="local" and ranking!="skipped" else wording
    return dict(report,checks=checks,first=first,advice=advice,status=status,
                ranking_status=ranking,wording_status=wording,model_selected=ranking=="validated",
                elapsed_ms=round(1000*(monotonic()-started)),authority=False)
