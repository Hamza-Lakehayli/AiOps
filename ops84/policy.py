"""Generate declarative, local signal contracts. Never execute instructions from a document."""

from collections import defaultdict
import json
import math
from pathlib import Path

from ops812.graph import COMPUTE, IDENTIFIER, validate
from .extract import extract_model, fingerprint


FIELDS = dict(latency_p95="duration_ms", error_rate="status", cpu="cpu_ratio",
              db_limit="db_used", db_wait="db_wait_ms", timeout="duration_ms",
              queue_depth="queue_depth", oldest_age="oldest_age_s")
TIME = {"ms":.001, "s":1, "seconds":1, "second":1, "seconde":1, "secondes":1}
MAX_SIZE = 16*1024*1024


def normalize(fact):
    metric, value, unit = fact["metric"], fact["value"], fact["unit"]
    if not math.isfinite(value) or value < 0:
        raise ValueError("Invalid documented number")
    if metric in ("error_rate", "cpu"):
        if unit != "%" or value > 100:
            raise ValueError("Expected percentage")
        value /= 100
    elif metric in ("db_limit", "queue_depth"):
        allowed = ("", "connection", "connections", "connexion", "connexions") if metric == "db_limit" else (
            "", "job", "jobs", "tâche", "tâches")
        if unit not in allowed or not value.is_integer() or metric == "db_limit" and value == 0:
            raise ValueError("Expected count")
        value = int(value)
    else:
        if unit not in TIME or not value:
            raise ValueError("Expected positive duration")
        value = round(value*TIME[unit]*(1 if metric == "oldest_age" else 1000), 9)
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Invalid duration")
    strict = fact["comparator"] in ("<", "below", "is below", "must be below",
                                    "doit être inférieure à", "doit être inférieur à", "inférieur à", "inférieure à")
    return value, ">=" if strict or metric in ("db_limit", "db_wait", "timeout") else ">"


def compile_policy(paths, namespace):
    parts = namespace.split("/")
    if len(parts) != 4 or not all(IDENTIFIER.fullmatch(x) for x in parts):
        raise ValueError("Expected organization/environment/journey/application")
    source = extract_model(paths)
    nodes, edges, hints, checks, signatures, instructions, endpoints = {}, [], [], {}, {}, [], []
    gaps = source["gaps"]
    for f in source["facts"]:
        if f["kind"] != "node":
            continue
        name = f["node"]
        node = nodes.setdefault(name, dict(kind=f["type"], version=None, refs=[]))
        if node["kind"] != f["type"] or f["version"] and node["version"] not in (None, f["version"]):
            raise ValueError(f"Conflicting declarations for {name}")
        node["version"] = f["version"] or node["version"]
        node["refs"].append(f["ref"])

    for f in source["facts"]:
        name, kind, ref = f["node"], f["kind"], f["ref"]
        if name not in nodes:
            raise ValueError(f"Undeclared service: {name}")
        if kind == "edge":
            if f["target"] not in nodes:
                gaps.append(dict(node=name, reason="unknown_dependency", ref=ref))
                continue
            if f["hint"]:
                hints.append(f)
                continue
            edges.append(dict(source=name, relation=f["relation"], target=f["target"], ref=ref))
        elif kind == "limit":
            metric = f["metric"]
            try:
                threshold, breach = normalize(f)
            except ValueError:
                gaps.append(dict(node=name, reason="invalid_unit_or_value", ref=ref))
                continue
            aggregate = metric in ("latency_p95", "error_rate")
            rule = dict(service=name, metric=metric, field=FIELDS[metric], threshold=threshold,
                        breach=breach, minimum=20 if aggregate else 1,
                        window_s=60 if aggregate else 30)
            key = name, metric
            if key in checks and checks[key][0] != rule:
                raise ValueError(f"Conflicting limits for {name}.{metric}")
            checks.setdefault(key, (rule, []))[1].append(ref)
        elif kind == "signature":
            key = name, f["code"]
            if key in signatures and signatures[key]["description"] != f["description"]:
                raise ValueError(f"Conflicting log signatures for {name}")
            signatures[key] = f
        elif kind == "check":
            instructions.append(f)
        elif kind == "endpoint":
            endpoints.append(f)

    # Unversioned services are inspectable, but cannot consume observations.
    topology = {k:dict(kind=v["kind"], version=v["version"] or "unknown") for k,v in nodes.items()}
    links = {(e["source"], e["relation"], e["target"]) for e in edges}
    validate(topology, [list(e) for e in links])
    rules = [dict(**body, refs=refs) for body,refs in checks.values()]
    required = defaultdict(set)
    for rule in rules:
        required[rule["service"]].add(rule["field"])
    for service, _ in signatures:
        required[service].add("code")
    for name, node in nodes.items():
        if node["kind"] not in COMPUTE:
            continue
        if not node["version"]:
            gaps.append(dict(node=name, reason="undocumented_version"))
        if not required[name]:
            gaps.append(dict(node=name, reason="no_documented_checks"))
        if ("db_used" in required[name]) != ("db_wait_ms" in required[name]):
            gaps.append(dict(node=name, reason="pool_needs_occupancy_and_wait"))
    if not any(node["version"] and required[name] for name,node in nodes.items() if node["kind"] in COMPUTE):
        gaps.append(dict(reason="no_runnable_checks"))
    return dict(schema=1, namespace=namespace, nodes=nodes, edges=edges, dependency_hints=hints,
                endpoints=endpoints, checks=rules, signatures=list(signatures.values()), instructions=instructions,
                required={k:sorted(v) for k,v in required.items()}, gaps=gaps, references=source["references"],
                defaults=dict(max_age_s=30, max_events=4096, max_line_bytes=16384),
                history_required=False, learning=False, authority=False)


def save(policy, path):
    ref = fingerprint(policy)
    content = json.dumps(dict(ref=ref, policy=policy), ensure_ascii=False, allow_nan=False, indent=2).encode()
    if len(content) > MAX_SIZE:
        raise ValueError("Contract too large")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(content)
    return ref


def load(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_SIZE+1)
    if len(raw) > MAX_SIZE:
        raise ValueError("Contract too large")
    package = json.loads(raw)
    policy = package["policy"]
    if (package["ref"] != fingerprint(policy) or policy["schema"] != 1 or policy["authority"]
            or policy["learning"] or policy["history_required"]):
        raise ValueError("Changed or unsupported contract")
    for ref, item in policy["references"].items():
        if ref != fingerprint([dict(file=item["file"], sha256=item["sha256"]), item["locator"], item["statement"]]):
            raise ValueError("Invalid source reference")
    return policy
