"""Render one verified V8.2 investigation as a local French Markdown report."""

import json
import sys

from .investigate import verify

TITLES = {
    "gateway_failure":"Échecs localisés à la passerelle",
    "order_failure":"Échecs localisés au service de commandes",
    "payment_failure":"Échecs localisés au paiement",
    "gateway_latency":"Temps élevé à la passerelle, hors appel aux commandes",
    "order_latency":"Temps élevé côté commandes, hors paiement",
    "payment_latency":"Temps dominé par le paiement",
    "payment_pool":"Saturation probable du pool de connexions du paiement",
    "payment_cpu":"Pression CPU probable sur le paiement",
    "worker_slowdown":"Baisse du débit de traitement",
    "demand_surge":"Hausse des entrées dans la file",
    "unknown":"Cause indéterminée",
}


def render(report):
    verify(report)
    symptom = report["impact"]
    value, count = symptom["value"]["value"], symptom["value"]["count"]
    measure = f"{value:.1f} ms (P95)" if symptom["code"] == "checkout_latency" else f"{100*value:.2f} %"
    model = report["advisor"]
    lines = [f'# {TITLES[report["immediate"]]}', "",
             f'**Impact :** {symptom["code"]} : {measure} sur {count} observations. `{symptom["id"]}`',
             f'**Localisation :** {report["location"]} · **Niveau :** {report["confidence"]}.',
             "**Déclencheur sous-jacent :** non vérifié. Observation seule.",
             f'**Avis :** {model["provider"]} / {model["status"]}.']
    if report.get("source") == "synthetic_demo":
        lines.insert(0, "> Démonstration synthétique, sans impact client réel.\n")
    if model["status"] != "validated":
        lines.append("Le classement affiché provient des règles locales.")
    lines += ["", "## Chronologie par rapport à la confirmation", ""]
    for item in report["timeline"]:
        offset = item["at"]-report["cutoff"]
        lines.append(f'- {offset:+.1f} s : {item["event"]} {item.get("service", "")} `{item["reference"]}`')
    lines += ["", "## Hypothèses et contre-indications", ""]
    by_code = {c["code"]:c for c in report["alternatives"]}
    ranking = report["ranking"]
    for code in ranking+[k for k in by_code if k not in ranking]:
        prefix = f'{ranking.index(code)+1}.' if code in ranking else "-"
        lines.append(f'{prefix} {TITLES[code]} ({by_code[code]["status"]})')
        for test in by_code[code]["tests"]:
            label = {"missing":"Manque", "support":"Pour", "contradiction":"Contre"}[test["result"]]
            lines.append(f'   - {label} : {test["predicate"]} `{test["reference"]}`')
    follow = report["follow_up"]
    detail = {k:v for k,v in follow.items() if k not in ("tool", "next_check", "authority", "references")}
    lines += ["", "## Vérification suivante", "", follow["next_check"],
              f'- `{follow["tool"]}` : `{json.dumps(detail)}`',
              "- Sources : "+", ".join(f"`{ref}`" for ref in follow["references"]),
              "", "## Observations et références", ""]
    for fact in report["observations"]:
        content = json.dumps(fact["value"], ensure_ascii=False, allow_nan=False)
        lines.append(f'- `{fact["id"]}` {fact["code"]} ({fact.get("source", "projection")}) : `{content}`')
    for path in report["topology"].get("observed_paths", []):
        lines.append(f'- {" → ".join(path["path"])} : {path["trace_count"]} traces liées.')
    for hit in report["documentation"].get("hits", []):
        if hit["citation"] == report.get("passage"):
            lines.append(f'- Document : `{hit["file"]}` · {hit["locator"]} · `{hit["citation"]}`')
    for ref in report["runbooks"]:
        lines.append(f"- Procédure : `{ref}`")
    for prior in report["knowledge"].get("incidents", []):
        lines.append(f'- Rétablissement antérieur observé : `{prior["ref"]}` (causalité non établie).')
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        print(render(json.loads(sys.stdin.read().lstrip("\ufeff"))))
    except (TypeError, KeyError, ValueError, IndexError):
        sys.exit("Rapport incomplet ou références invalides.")
