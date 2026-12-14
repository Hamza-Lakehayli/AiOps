"""Offline prose-to-contract adapter. Preserve the source of every normalized fact."""

from pathlib import Path
import re
from tempfile import TemporaryDirectory

from ops84.extract import CODE, EDGE, LIMITS, NAME, NODE, VERSION, fingerprint, read_sources
from ops84.policy import compile_policy

SERVICE = re.compile(
    rf"(?:(?:the|le|la)\s+)?(?:service|api|worker|consommateur)\s+`?({NAME})`?"
    rf"\s*(?:[-—:(,]\s*)?(?:(?:version|release)\s*[:=]?\s*)?({VERSION})\)?(?:\s*[:,—-]?\s+(.*))?", re.I)
NAMED = re.compile(
    rf"(?:(?:the|le|la)\s+)?`?({NAME})`?\s+(?:api|service|worker)\s*[(,:—-]?\s*"
    rf"(?:(?:runs(?: on)?|utilise)\s+)?(?:version\s+|release\s+)?({VERSION})\)?(?:\s+(.*))?", re.I)
RELATION = re.compile(
    rf"(?:(?:the|le|la)\s+)?(?:service\s+)?(?:({NAME})\s+)?"
    r"(?:calls|invokes|sends requests to|forwards requests to|contacts|appelle|interroge|"
    rf"envoie ses requêtes à)\s+(?:(?:the|le|la|service|api)\s+)*`?({NAME})`?(?:\s+(?:service|api))?", re.I)
OBJECTIVE = re.compile(
    r"(?:(?:the|la|le|son|its|our)\s+)?(?:http\s+)?"
    r"(p95(?: request)? latency|latency p95|latence p95|95th percentile latency|"
    r"request timeout|timeout|délai de requête|error rate|taux d.erreurs?|cpu usage|utilisation cpu|"
    r"connection pool size|taille du pool|connection acquisition timeout|queue depth|oldest age|"
    r"database lock wait|sql lock wait|attente de verrou sql)"
    r"\s+(?:is set to|is limited to|is capped at|is|should stay|must stay|must remain|should be|"
    r"must be|must not exceed|est fixé à|est limitée? à|doit rester|ne doit pas dépasser|est)"
    r"\s*(?:(below|under|less than|inférieure? à|sous|at most|au plus)\s+)?"
    r"(\d+(?:[.,]\d+)?)\s*(milliseconds?|millisecondes?|ms|seconds?|secondes?|s|%|connections?|connexions?|jobs?|tâches?)?", re.I)
LOCK = re.compile(r"(?:database lock wait|sql lock wait|attente de verrou sql)\s*[:=]\s*(\d+(?:[.,]\d+)?)\s*(ms|s)", re.I)


def normalize(text, current):
    """No numeric default and no automatic execution of examples or recommendations."""
    clean = text.strip().lstrip("#*- ").strip().replace("**", "").rstrip(".;")
    if not clean:
        return [], current
    if node := NODE.fullmatch(clean):
        return [clean], node[2].lower()
    if match := SERVICE.fullmatch(clean) or NAMED.fullmatch(clean):
        name, version, rest = match.groups()
        kind = "Worker" if re.search(r"\b(worker|consommateur)\b", clean[:match.start(2)], re.I) else "Service"
        lines = [f"{kind} {name} {version}"]
        if rest and not re.search(r"\b(?:not|never|pas|jamais)\b", rest, re.I):
            relation = RELATION.fullmatch(rest)
            if relation and not relation[1]:
                lines.append(f"{name} calls {relation[2]}")
        return lines, name.lower()
    if match := RELATION.fullmatch(clean):
        origin = match[1] or current
        if origin and origin.lower() in ("it","il","elle"):
            origin = current
        if origin:
            return [f"{origin} calls {match[2]}"], current
    if EDGE.fullmatch(clean) or CODE.fullmatch(clean) or any(p.fullmatch(clean) for p in LIMITS.values()):
        return [clean], current
    if match := OBJECTIVE.fullmatch(clean):
        metric, strict, value, unit = match.groups()
        metric = metric.lower()
        if metric in ("p95 request latency", "95th percentile latency"):
            metric = "P95 latency"
        if metric == "timeout":
            metric = "Request timeout"
        if "lock wait" in metric or "verrou" in metric:
            metric = "SQL lock wait"
        if unit and unit.lower().startswith("milli"):
            unit = "ms"
        comparison = "<" if strict and strict.lower() not in ("at most","au plus") else ":"
        return [f"{metric} {comparison} {value} {unit or ''}".strip()], current
    if text.lstrip().startswith("#"):
        return [], None
    return [clean], current


def compile_documents(paths, namespace):
    """Preserve the V8.4 contract schema and resolve citations to original lines."""
    lines, provenance, locks, prior, current = [], {}, {}, None, None
    gaps = []
    for source, locator, raw in read_sources(paths):
        if source != prior:
            current, prior = None, source
            lines.append("# Document")
        if len(raw) > 4096:
            raise ValueError("Ligne trop longue")
        for sentence in re.split(r"(?<=[.;])\s+", raw):
            if not sentence.strip():
                continue
            if locator.startswith(("GET ", "POST ", "PUT ", "PATCH ", "DELETE ")):
                # The original OpenAPI adapter already knows endpoint identity.
                if current:
                    provenance.setdefault("operations", []).append((current, source, locator))
                continue
            normalized, current = normalize(sentence, current)
            if not normalized and re.search(r"\d", sentence):
                gaps.append(dict(reason="unparsed", file=source["file"], locator=locator))
            if not current and not normalized:
                lines.append("# Section")
            for statement in normalized:
                location = dict(**source, locator=locator, statement=sentence.strip(), normalized=statement)
                if match := LOCK.fullmatch(statement):
                    wait = float(match[1].replace(",", "."))*(1000 if match[2].lower() == "s" else 1)
                    if not current or not 0 < wait <= 3600000:
                        raise ValueError("Seuil de verrou invalide")
                    if current in locks and locks[current][0] != wait:
                        raise ValueError("Seuils de verrou incompatibles")
                    locks[current] = wait, location
                    continue
                # Unrecognized statements do not become rules or enter the stored contract.
                if not (NODE.fullmatch(statement) or EDGE.fullmatch(statement) or CODE.fullmatch(statement)
                        or re.match(r"^(?:check|verify|vérifier|contrôle)\s*:", statement, re.I)
                        or any(p.fullmatch(statement) for p in LIMITS.values())):
                    if re.search(r"\d|timeout|latency|seuil|latence|slo|limit|wait|verrou", statement, re.I):
                        gaps.append(dict(reason="unparsed", file=source["file"], locator=locator))
                    continue
                lines.append(statement)
                provenance[f"line {len(lines)}"] = location
        if len(lines)+len(gaps) > 1200:
            raise ValueError("Trop de déclarations")

    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"normalized.md"
        path.write_text("\n".join(lines), encoding="utf8")
        policy = compile_policy([path], namespace)
    refs = {}
    def cite(location):
        original = {k:location[k] for k in ("file","sha256")}
        ref = fingerprint([original, location["locator"], location["statement"]])
        refs[ref] = {**original, "locator":location["locator"], "statement":location["statement"]}
        return ref

    remap = {ref:cite(provenance[doc["locator"]]) for ref,doc in policy["references"].items()}
    transforms = []
    for location in (loc for key,loc in provenance.items() if key != "operations"):
        if location["statement"].strip().lstrip("#*- ").rstrip(".;") != location["normalized"]:
            transforms.append(dict(ref=cite(location), normalized=location["normalized"]))
    for item in [*policy["nodes"].values(), *policy["checks"], *policy["signatures"], *policy["instructions"],
                 *policy["edges"], *policy["dependency_hints"], *policy["gaps"]]:
        if "ref" in item:
            item["ref"] = remap[item["ref"]]
        if "refs" in item:
            item["refs"] = [remap[r] for r in item["refs"]]
        if item.get("locator") in provenance:
            loc = provenance[item["locator"]]
            item.update(file=loc["file"], locator=loc["locator"])
    for service, source, operation in provenance.get("operations", []):
        ref = cite(dict(**source, locator=operation, statement=operation))
        policy["endpoints"].append(dict(kind="endpoint", node=service, operation=operation, ref=ref))
    policy["lock_checks"] = {name:dict(threshold_ms=wait, ref=cite(loc)) for name,(wait,loc) in locks.items()}
    policy["references"] = refs
    policy["gaps"].extend(gaps)
    policy["transformations"] = transforms
    return policy
