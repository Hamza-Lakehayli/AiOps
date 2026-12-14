"""Read documented expectations locally. No telemetry, model or network required."""

from hashlib import sha256
import json
from pathlib import Path
import re

from ops811.sources import MAX_FILE, MAX_PASSAGES, extract

NAME = r"[a-z][a-z0-9_-]{0,63}"
VERSION = r"v?\d[\w.-]{0,62}"
KINDS = {"service":"service", "worker":"worker", "consommateur":"worker", "database":"database",
         "base de données":"database", "queue":"queue", "file":"queue", "cache":"cache", "external":"external"}
RELATIONS = {"calls":"calls", "appelle":"calls", "depends on":"calls", "dépend de":"calls",
             "writes to":"writes", "écrit dans":"writes", "reads from":"reads", "lit dans":"reads",
             "produces to":"produces", "alimente":"produces", "consumes from":"consumes",
             "consomme":"consumes", "stored in":"stored_in", "stockée dans":"stored_in"}
METRICS = {
    "latency_p95": r"p95 latency|latency p95|latence p95|p95",
    "error_rate": r"error rate|taux d.erreurs?",
    "cpu": r"cpu(?: usage)?|utilisation cpu",
    "queue_depth": r"queue depth|profondeur de file",
    "oldest_age": r"oldest (?:job )?age|âge de tête",
    "db_limit": r"(?:database |connection )?pool size|taille du pool(?: de connexions)?",
    "db_wait": r"connection acquisition timeout|acquisition timeout|délai d.acquisition",
    "timeout": r"request timeout|délai de requête",
}
COMPARISON = (r"must not exceed|must be below|is below|below|at most|ne doit pas dépasser|"
              r"doit être inférieur(?:e)? à|maximum|inférieur(?:e)? à|<=|<|≤|:|=")
LIMITS = {key:re.compile(rf"(?:{phrase})\s*({COMPARISON})\s*(\d+(?:[.,]\d+)?)\s*"
                          r"(ms|s|%|seconds?|secondes?|jobs?|tâches?|connections?|connexions?)?", re.I)
          for key,phrase in METRICS.items()}
NODE = re.compile(rf"(?:(?:the|le|la)\s+)?({'|'.join(KINDS)})\s*:?\s+`?({NAME})`?"
                  rf"(?:\s*[,:( ]\s*(?:version\s*[:=]?\s*)?({VERSION})\)?)?", re.I)
EDGE = re.compile(rf"(?:(?:(?:the|le|la) )?(?:service )?`?({NAME})`?\s+)?({'|'.join(RELATIONS)})"
                  rf"\s*:?\s+(?:(?:the|le|la) )?(?:service )?`?({NAME})`?", re.I)
CODE = re.compile(r"(?:error(?: code)?|erreur|code)\s+([A-Z][A-Z0-9_.-]{1,63})\s*[:–-]\s*(.+)", re.I)


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read_sources(paths):
    """Read explicitly named files once; never follow a URL, directive or document link."""
    total = 0
    if not 1 <= len(paths) <= 100:
        raise ValueError("Expected 1–100 local files")
    for item in paths:
        path = Path(item)
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected a local file")
        with path.open("rb") as stream:
            raw = stream.read(MAX_FILE+1)
        total += len(raw)
        if len(raw) > MAX_FILE or total > 32*1024*1024:
            raise ValueError("Source budget exceeded")
        ext = path.suffix.lower()
        source = dict(file=path.name, sha256=sha256(raw).hexdigest())
        if ext in (".md", ".txt"):
            for i,line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
                yield source, f"line {i}", line
        elif ext in (".yml", ".yaml", ".json"):
            import yaml
            try:
                spec = yaml.safe_load(raw) if ext != ".json" else json.loads(raw)
            except yaml.YAMLError as exc:
                raise ValueError("Invalid configuration") from exc
            if not isinstance(spec, dict):
                raise ValueError("Expected OpenAPI or Compose object")
            if "services" in spec and "openapi" not in spec:
                for name, definition in spec["services"].items():
                    if not re.fullmatch(NAME, name):
                        raise ValueError("Invalid Compose service")
                    image = definition.get("image", "")
                    tag = image.rsplit(":", 1)[-1] if ":" in image else ""
                    version = " "+tag if re.fullmatch(VERSION, tag) else ""
                    yield source, f"services.{name}", f"Service {name}{version}"
                    for target in definition.get("depends_on", []):
                        if not re.fullmatch(NAME, target):
                            raise ValueError("Invalid Compose dependency")
                        yield source, f"services.{name}.depends_on", f"{name} depends on {target}"
            else:
                info = spec.get("info", {})
                title = info.get("title", "")
                version = str(info.get("version", ""))
                if re.fullmatch(NAME, title, re.I) and re.fullmatch(VERSION, version):
                    yield source, "info", f"Service {title} {version}"
                yield from ((source, loc, text) for loc,text in extract(ext, raw))
        else:
            for locator,text in extract(ext, raw):
                for line in text.splitlines():
                    yield source, locator, line


def extract_model(paths):
    facts, references, gaps = [], {}, []
    current = prior = None
    for source, locator, line in read_sources(paths):
        if prior != source:
            prior, current = source, None
        heading = line.lstrip().startswith("#")
        line = line.strip().lstrip("#*- ").replace("**", "").strip()
        if not line:
            continue
        if len(line) > 4096:
            raise ValueError("Document line too long")
        for text in re.split(r"(?<=[.;])\s+", line):
            text = text.rstrip(".;").strip()
            ref = fingerprint([source, locator, text])
            def add(kind, name, **values):
                if not name:
                    gaps.append(dict(reason="missing_service", file=source["file"], locator=locator))
                    return
                references[ref] = dict(**source, locator=locator, statement=text)
                facts.append(dict(kind=kind, node=name.lower(), ref=ref, **values))

            node = NODE.fullmatch(text)
            edge = EDGE.fullmatch(text)
            code = CODE.fullmatch(text)
            if node:
                kind, current, version = node.groups()
                add("node", current, type=KINDS[kind.lower()], version=version)
            elif edge:
                name, relation, target = edge.groups()
                add("edge", name or current, relation=RELATIONS[relation.lower()], target=target.lower(),
                    hint=relation.lower() in ("depends on", "dépend de"))
            elif code:
                add("signature", current, code=code[1], description=code[2])
            elif match := re.fullmatch(r"(?:check|verify|vérifier|contrôle)\s*:\s*(.+)", text, re.I):
                add("check", current, instruction=match[1])
            elif locator.startswith(("GET ", "POST ", "PUT ", "PATCH ", "DELETE ")):
                add("endpoint", current, operation=locator)
            else:
                for metric,pattern in LIMITS.items():
                    match = pattern.fullmatch(text)
                    if match:
                        add("limit", current, metric=metric, comparator=match[1].lower(),
                            value=float(match[2].replace(",", ".")), unit=(match[3] or "").lower())
                        break
                else:
                    if heading:
                        current = None
                    if re.search(r"\d|timeout|latency|seuil|latence|slo|limit", text, re.I):
                        gaps.append(dict(reason="unparsed", file=source["file"], locator=locator))
            if len(facts)+len(gaps) > MAX_PASSAGES:
                raise ValueError("Too many documented expectations")
    if not any(f["kind"] == "node" for f in facts):
        raise ValueError("No documented services found")
    return dict(facts=facts, references=references, gaps=gaps)
