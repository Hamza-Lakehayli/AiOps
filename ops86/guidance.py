"""Build local, attributable guidance from the evidence saved at confirmation."""

from ops84.extract import fingerprint
from ops88.agents import METRICS
from ops88.reasoning import references
from .impact import number


RECOVERY_COUNT = 3


def valid_source(key, source):
    """Use the original passage, not a later file or an edited instruction."""
    if not isinstance(source,dict) or not all(isinstance(source.get(k),str) for k in ("file","sha256","locator","statement")):
        return False
    origin = dict(file=source["file"],sha256=source["sha256"])
    return key == fingerprint([origin,source["locator"],source["statement"]])


def linked(case, candidate):
    if candidate["service"]==case["service"]:
        return True
    entries = case["inquiry"]["entries"]
    path = candidate["path"]
    return (bool(path) and all(entries.get(ref,{}).get("signal")=="span" for ref in path)
            and entries[path[-1]]["service"]==candidate["service"])


def procedures(case, subject=None):
    """Only the affected service or an evidenced descendant may supply a check."""
    inquiry = case.get("inquiry",{})
    targets = dict.fromkeys(h["service"] for h in inquiry.get("candidates",[])
                            if h["state"] in ("supported","symptom") and linked(case,h))
    facts = case["evidence"]
    entries = inquiry.get("entries",{})
    results = []
    for name in targets:
        if subject and name!=subject:
            continue
        for item in facts.get("next_checks",[]):
            if item["node"]!=name:
                continue
            key = item["ref"]
            source = facts.get("citations",{}).get(key)
            if not valid_source(key,source):
                continue
            alias = next((ref for ref,e in entries.items() if e["signal"]=="procedure"
                          and e["service"]==name and e["source"]==key and key in e["documents"]),None)
            if alias:
                results.append(dict(service=name,ref=alias,key=key,file=source["file"],locator=source["locator"]))
            if len(results)>=3:
                return results
    return results


def criteria(case):
    """Invert the actual breached comparator; never turn a proposed fix into an outcome."""
    facts = case["evidence"]
    if case["app"]=="host":
        return [f"{case['service'].upper()} < {number(facts['threshold'])} %"]
    checks = []
    if case.get("operation"):
        checks.append("réponse HTTP 2xx sur "+case["operation"])
    for item in facts.get("evidence",{}).values():
        if (item["service"]!=case["service"] or not item["breach"]
                or item.get("comparator") not in (">=",">") or item.get("metric") not in METRICS):
            continue
        title,unit = METRICS[item["metric"]]
        value = item["threshold"]*(100 if unit=="%" else 1)
        op = "<" if item["comparator"]==">=" else "≤"
        checks.append(f"{title} {op} {number(value)} {unit}".strip())
    if case["reason"] in ("Délai de connexion dépassé","Connexion impossible"):
        checks.append("réponse de la route de santé sans erreur")
    elif case["reason"].startswith("HTTP ") and not case.get("operation"):
        checks.append("réponse HTTP sans erreur")
    return checks


def verification(case):
    count = (case.get("onset") or {}).get("recovery_required",RECOVERY_COUNT)
    required = "trois observations saines consécutives" if count==3 else f"{count} observations saines consécutives"
    limits = criteria(case)
    return f"Vérifier {required}"+(" : "+" ; ".join(limits) if limits else "")+"."


def cited_case(item):
    """Recheck stored passage fingerprints before showing a citation or quoting it in chat."""
    facts = item["evidence"]
    inquiry = item["inquiry"]
    services = {item["service"],*(h["service"] for h in inquiry["candidates"] if linked(item,h))}
    allowed = {key for e in inquiry["entries"].values() if e.get("service") in services
               for key in e.get("documents",[])}
    citations = {ref:doc for ref,doc in facts.get("citations",{}).items()
                 if ref in allowed and valid_source(ref,doc)}
    checks = [v for v in facts.get("next_checks",[]) if v["ref"] in citations and v["node"] in services]
    return dict(item,evidence=dict(facts,citations=citations,next_checks=checks))


def provenance(case, probe=False):
    """Compact metadata only. Original document text stays on the case detail endpoint."""
    report = case.get("investigation",{})
    inquiry = case["inquiry"]
    selected = [h for h in inquiry["candidates"] if h["state"] in ("supported","symptom")]
    refs = list(dict.fromkeys(r for h in selected[:3] for r in references(h) if r in inquiry["entries"]))
    suggestions = report.get("advice")
    if suggestions is None and report.get("first"):
        # Older reports did not keep generated and deterministic sentences separately.
        origin = "legacy" if report.get("status")=="validated" else "rules"
        suggestions = [dict(origin=origin,text=report["first"])]
    return dict(measurement="host" if case["app"]=="host" else "probe" if probe else "event",
                finding="rules",references=refs,procedures=procedures(case),
                advice=suggestions or [],criteria=criteria(case),
                plan="catalogue" if case.get("proposal") else None)
