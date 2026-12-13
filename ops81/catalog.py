"""Versioned, read-only diagnostic procedures for the v1 shop."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Guide:
    key: str
    revision: int
    finding: str
    observation: str
    purpose: str
    title: str
    check: str


CONTEXT = {
    "queue_pressure": ("fulfilment_delay", ("fulfilment",)),
    "payment_latency": ("checkout_latency", ("gateway", "orders", "payments")),
    "gateway_only_errors": ("checkout_errors", ("gateway", "orders")),
}

GUIDES = (
    Guide("fifo-flow", 1, "queue_pressure", "net_jobs", "compare_inflow_and_throughput",
          "File : croissance durable",
          "Comparer les entrées aux fins sur 60 et 300 s. Si la tendance s’inverse, vérifier une pointe passagère."),
    Guide("fifo-head", 1, "queue_pressure", "queue_depth", "check_oldest_pending_job",
          "File : progression du consommateur",
          "Comparer l’âge de la plus ancienne tâche à la profondeur. Vérifier les fins récentes avant de conclure à un blocage."),
    Guide("pay-tail", 1, "payment_latency", "p95_ms", "compare_payment_latency",
          "Paiement : latence élevée",
          "Comparer le P95 des paiements liés à celui des commandes. Vérifier la taille des deux échantillons."),
    Guide("pay-path", 1, "payment_latency", "linked_spans", "inspect_payment_trace_coverage",
          "Paiement : couverture des traces",
          "Vérifier la chaîne passerelle → commandes → paiements. Distinguer les segments manquants des appels lents."),
    Guide("edge-errors", 1, "gateway_only_errors", "failed_spans", "compare_gateway_and_order_errors",
          "Passerelle : localisation des erreurs",
          "Comparer les échecs de la passerelle et des commandes. Vérifier si les requêtes ont atteint le service suivant."),
)
