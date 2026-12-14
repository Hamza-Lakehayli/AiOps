"""Exercise both local search modes, the graph and optional historical shop cases."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic, time

from lab7 import evidence
from ops7.profile import ROOT, load_profile
from ops8.advisor import advise
from ops8.investigate import JOURNEY, SCOPE, investigate
from ops81 import memory, retrieve
from ops811 import library

SHOP = ROOT/"knowledge/shop/application.json"
KEY = library.namespace(SCOPE, JOURNEY, "shop")
QUESTIONS = (
    ("Comment interpréter pool_usage et la concurrence HTTP ?", "payments.md", "pool_usage"),
    ("Que signifie une autorisation timeout_after_commit ?", "payments.md", "Délai dépassé"),
    ("Clé d'idempotence réutilisée avec un contenu différent", "orders.md", "idempotence"),
    ("À quel moment un bail de tâche expire-t-il ?", "storage.md", "Bail"),
    ("queue_depth et oldest_age augmentent ensemble", "fulfilment.md", "croissance"),
    ("Quels services partagent le stockage SQLite ?", "storage.md", "Stockage"),
    ("Expiration de session et refus client 401", "gateway.md", "Session"),
    ("GET orderStatus statut 404", "checkout.openapi.yaml", "GET /orders"),
    ("Comment corréler les segments parent et enfant ?", "architecture.md", "Corrélation"),
    ("Stabilité du rétablissement après une rechute", "fulfilment.md", "Stabilité"),
)


def queries(package, method):
    ranks, actual = [], set()
    for text, filename, locator in QUESTIONS:
        result = library.search(package, text, package["nodes"], method, limit=3)
        actual.add(result["method"])
        rank = None
        for i, hit in enumerate(result["hits"], 1):
            part = library.resolve(package, hit["citation"])
            if part["file"] == filename and locator in part["locator"]:
                rank = i
        ranks.append(rank)
    return dict(queries=len(ranks), top1=ranks.count(1), top3=sum(bool(x) for x in ranks),
                ranks=ranks, methods=sorted(actual))


def archive(home, path, package, provider):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        ids = db.execute("""SELECT id FROM incidents WHERE scope=? AND journey=?
                            ORDER BY opened DESC LIMIT 10""", (SCOPE, JOURNEY)).fetchall()
    if not ids:
        raise ValueError("No incidents in profile")
    for ref in memory.put(home, memory.guide_documents()):
        memory.review(home, ref, "approve")
    results = []
    for uid, in ids:
        start = monotonic()
        case = investigate(path, uid, context_home=home, mode="current")
        if library.read(home, KEY, case["cutoff"]) is not None:
            raise ValueError("Unexpected historical knowledge")
        context = case["application_context"]
        if context["status"] != "ready":
            results.append(dict(family=case["family"], status=context["status"]))
            continue
        case["knowledge"] = retrieve.retrieve(home, case, "current")
        answer = advise(case, provider)
        topology = context["topology"]
        hits = context["documentation"]["hits"]
        item = dict(family=case["family"], finding=case["finding"], provider=answer["provider"],
                    status=answer["status"], seconds=round(monotonic()-start, 3),
                    top_document=hits[0]["file"] if hits else None,
                    observed_paths=topology["observed_paths"],
                    declared_only=sum(e["status"] == "declared_only" for e in topology["edges"]))
        if answer["status"] == "validated":
            guide = next(h for h in case["knowledge"]["runbooks"] if h["ref"] == answer["runbook"])
            part = library.resolve(package, answer["passage"])
            if (guide["key"] not in part["checks"] or answer["passage"] not in {h["citation"] for h in hits}
                    or not set(answer["references"]) <= set(case["hypotheses"][0]["support"])
                    or not set(answer["observed_edges"]) <= {e["ref"] for e in topology["edges"]
                                                           if e["status"] == "corroborated"}):
                raise ValueError("Unverifiable advisor citation")
            item.update(guide=guide["key"], cited_file=part["file"], locator=part["locator"],
                        path_corroborated=answer["path_corroborated"])
        results.append(item)
    return results


def run(path=None, provider="off", hybrid=True):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        ref = library.stage(home, SHOP)
        if library.read(home, KEY, time()) is not None:
            raise ValueError("Draft visible")
        library.review(home, ref, "approve")
        package = library.read(home, KEY, time())
        methods = ("lexical", "hybrid") if hybrid else ("lexical",)
        report = dict(package=ref, sources=len({p["file"] for p in package["passages"]}),
                      passages=len(package["passages"]), nodes=len(package["nodes"]), edges=len(package["edges"]),
                      queries={method:queries(package, method) for method in methods},
                      code=evidence.code("ops811.library", "ops811.sources", "ops812.graph", "ops812.context",
                                         "ops8.investigate", "ops8.advisor", "ops81.retrieve", "lab812.evaluate"),
                      authority=False)
        if path is not None:
            report["retrospective"] = archive(home, path, package, provider)
        library.review(home, ref, "withdraw")
        if library.read(home, KEY, time()) is not None:
            raise ValueError("Withdrawn package visible")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true")
    parser.add_argument("--advisor", choices=["off", "nvidia", "local"], default="off")
    parser.add_argument("--lexical-only", action="store_true")
    args = parser.parse_args()
    path = load_profile().home/"platform.sqlite" if args.archive else None
    print(json.dumps(run(path, args.advisor, not args.lexical_only), indent=2))
