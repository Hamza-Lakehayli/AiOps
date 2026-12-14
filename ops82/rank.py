"""Evidence checks, not calibrated probabilities. Unknown never counts as confirmation."""

from ops7.rules import FAMILIES

CHECKS = {
    "payment_pool": "Comparer acquisitions et libérations, attente et débit avant et après le changement.",
    "payment_cpu": "Vérifier le temps CPU par requête et les limites du service de paiement.",
    "payment_latency": "Séparer le temps de calcul du paiement, les attentes SQL et les appels externes.",
    "order_latency": "Ventiler le temps du service commandes hors paiement entre stockage et transport.",
    "gateway_latency": "Examiner le temps d’attente de la passerelle avant et après l’appel aux commandes.",
    "gateway_failure": "Vérifier les rejets à l’entrée et les requêtes sans segment aval.",
    "order_failure": "Comparer les erreurs des commandes aux résultats d’autorisation sur les mêmes traces.",
    "payment_failure": "Vérifier les échecs et délais d’autorisation sans confondre refus client et erreur serveur.",
    "demand_surge": "Comparer la demande à la capacité soutenable et vérifier si la pointe se résorbe.",
    "worker_slowdown": "Comparer les temps de service, l’âge de tête et les verrous d’écriture au régime habituel.",
    "unknown": "Compléter les mesures manquantes ou départager les signaux contradictoires.",
}
LOCATIONS = {"payment_pool":"payments", "payment_cpu":"payments", "payment_latency":"payments",
             "order_latency":"orders", "gateway_latency":"gateway", "gateway_failure":"gateway",
             "order_failure":"orders", "payment_failure":"payments", "worker_slowdown":"fulfilment",
             "demand_surge":"fulfilment"}


def rank(case, probes):
    family = case["family"]
    if family not in FAMILIES or probes["cutoff"] != case["cutoff"]:
        raise ValueError("Invalid diagnostic target")
    facts = probes["facts"]
    candidates = []

    def value(name):
        return facts[name]["value"]

    def test(name, predicate, passed):
        return dict(reference=facts[name]["id"], predicate=predicate,
                    result="missing" if passed is None else "support" if passed else "contradiction")

    def propose(code, tests, tier=1):
        status = ("opposed" if any(t["result"] == "contradiction" for t in tests) else
                  "insufficient" if any(t["result"] == "missing" for t in tests) else "supported")
        candidates.append(dict(code=code, location=LOCATIONS[code], tests=tests, status=status,
                               specificity=tier, next_check=CHECKS[code]))

    quality = value("quality")
    if family == "checkout_latency":
        path = value("paths")
        slow = path["counts"].get("slow", 0)
        matched = path["counts"].get("matched_slow", 0)
        ready = all(quality.get(s) == "ready" for s in ("gateway", "orders", "payments"))
        complete = ready and matched >= 5 and matched >= .8*slow
        def path_tests(service):
            share = path["median_shares"].get(service)
            return [test("quality", "path_visible", True if ready else None),
                    test("paths", "matched_slow_requests", True if complete else None),
                    test("paths", service+"_dominates", share >= .60 if complete and share is not None else None)]
        propose("gateway_latency", path_tests("gateway"))
        propose("order_latency", path_tests("orders"))
        propose("payment_latency", path_tests("payments"))
        # A hot HTTP gauge is not database evidence. Demand simultaneous pool and wait observations.
        pool, cpu = value("db_pool"), value("cpu_ratio")
        propose("payment_pool", path_tests("payments")+[
            test("db_pool", "saturated_and_waiting", pool["blocked"] >= .67 if pool else None)], 2)
        propose("payment_cpu", path_tests("payments")+[
            test("cpu_ratio", "sustained_high_cpu", cpu >= .90 if cpu is not None else None)], 2)
    elif family == "checkout_errors":
        counts = value("paths")["counts"]
        errors, orders, payments = (counts.get(k, 0) for k in ("errors", "order_errors", "payment_errors"))
        successes = counts.get("requests", 0)-errors
        visible = all(quality.get(s) == "ready" for s in ("gateway", "orders", "payments"))
        enough = errors >= 2 and successes >= 10 and counts.get("paired_success", 0) >= .8*successes
        for code, observed in (("gateway_failure", errors-orders), ("order_failure", orders-payments),
                               ("payment_failure", payments)):
            propose(code, [test("quality", "path_visible", True if visible else None),
                           test("paths", "error_sample", True if enough else None),
                           test("paths", code+"_dominates", observed >= .8*errors if enough else None)])
    else:
        current, base = value("current_worker"), value("baseline_worker")
        rate, capacity = current["arrivals"], current["completions"]
        baseline = base["arrivals"], base["completions"]
        ready = all(v is not None for v in (rate, capacity, current["depth"], current["oldest_s"]))
        comparable = all(v is not None and v > 0 for v in baseline)
        shared = [test("current_worker", "overdue_and_growing",
                       current["depth"] > 10 and current["oldest_s"] >= 120 and rate > capacity if ready else None),
                  test("baseline_worker", "baseline_available", True if comparable else None)]
        propose("demand_surge", shared+[test("current_worker", "arrivals_above_baseline",
                rate >= 1.4*baseline[0] if ready and comparable else None)])
        propose("worker_slowdown", shared+[test("current_worker", "throughput_below_baseline",
                capacity <= .75*baseline[1] if ready and comparable else None)])

    eligible = sorted((c for c in candidates if c["status"] == "supported"),
                      key=lambda c:(-c["specificity"], c["code"]))
    tied = len(eligible) >= 2 and eligible[0]["specificity"] == eligible[1]["specificity"]
    location = {c["location"] for c in eligible}
    return dict(candidates=candidates, ranking=[] if tied else [c["code"] for c in eligible],
                location=next(iter(location)) if len(location) == 1 else "unknown",
                reason="competing_signals" if tied else "supported" if eligible else "insufficient_evidence")
