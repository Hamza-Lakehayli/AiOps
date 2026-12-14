"""Attach local topology and passage citations to a time-bounded shop observation."""

import sqlite3
import time

from ops7.incidents import SERVICES
from ops7.windows import gauge
from ops81.memory import digest
from ops811 import library
from .graph import explain


QUESTIONS = {
    "checkout_latency": "checkout latency payment authorization P95 traces pool usage attente connexion latence",
    "checkout_errors": "checkout gateway 503 errors orders retry failed passerelle erreurs commandes",
    "fulfilment_delay": "fulfilment FIFO queue depth arrivals completions oldest age retard file traitement",
}


def enrich(home, case, versions, windows, mode="initial", method="lexical"):
    if mode not in ("initial", "current"):
        raise ValueError("Unexpected knowledge view")
    cutoff = case["cutoff"] if mode == "initial" else time.time()
    result = dict(mode=mode, library_cutoff=cutoff, evidence_cutoff=case["cutoff"], authority=False)
    try:
        key = library.namespace(case["scope"], case["journey"], "shop")
        package = library.read(home, key, cutoff)
        if not package:
            return dict(result, status="no_approved_package")
        if not library.compatible(package, versions):
            return dict(result, status="unknown_or_mismatched_release")
        origin = SERVICES[case["family"]]
        graph = explain(package, origin, windows[60]["spans"], case["cutoff"])
        targets = {origin, *graph["dependencies"]}
        signals = " ".join(sorted({f["code"] for f in case["evidence"]}))
        question = QUESTIONS[case["family"]] + " " + signals
        passages = library.search(package, question, targets, method)
        for hit in passages["hits"]:
            library.resolve(package, hit["citation"])
        resources = []
        if "payments" in targets:
            usage = gauge(windows, "pool_usage", "payments")
            resources.append(dict(service="payments", code="http_concurrency_ratio", value=usage,
                                  missing=["db_connections_in_use", "db_acquisition_wait_ms"],
                                  ref=digest([case["cutoff"], package["ref"], "payments", "pool_usage", usage])))
        return dict(result, status="ready", revision=package["revision"], approved=package["approved"],
                    versions=versions, topology=graph, documentation=passages, resources=resources)
    except (sqlite3.Error, KeyError, TypeError, ValueError, OSError):
        return dict(result, status="context_unavailable")


def citations(case, check):
    """Locally link an approved check to the retrieved source and relevant observed calls."""
    context = case.get("application_context", {})
    if context.get("status") != "ready":
        return {}
    graph = context["topology"]
    hits = context["documentation"]["hits"]
    passage = next((h for h in hits if check in h["checks"]), None)
    target = {"pay-path":"payments", "pay-tail":"payments", "edge-errors":"orders"}.get(check)
    path = graph["dependencies"].get(target, [])
    hops = set(zip(path, path[1:]))
    refs = [e["ref"] for e in graph["edges"] if e["status"] == "corroborated"
            and e["relation"] == "calls" and (e["source"], e["target"]) in hops]
    return dict(passage=passage["citation"] if passage else None, observed_edges=refs,
                path_corroborated=any(chain["path"] == path for chain in graph["observed_paths"]))
