"""Typed application dependencies, trace corroboration and bounded impact paths."""

from collections import defaultdict, deque
import re

from ops81.memory import digest

IDENTIFIER = re.compile(r"[a-z][a-z0-9_-]{0,63}")
COMPUTE = {"service", "worker"}
TARGETS = {
    "calls": COMPUTE | {"external"},
    "reads": {"database", "cache"},
    "writes": {"database", "cache"},
    "produces": {"queue"},
    "consumes": {"queue"},
    "stored_in": {"database"},
}


def validate(nodes, edges):
    if not isinstance(nodes, dict) or not 1 <= len(nodes) <= 100:
        raise ValueError("Expected 1–100 nodes")
    for name, data in nodes.items():
        if (not IDENTIFIER.fullmatch(name) or set(data) != {"kind", "version"}
                or data["kind"] not in COMPUTE | {"external", "database", "cache", "queue"}
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", data["version"])):
            raise ValueError("Invalid node")
    if not any(n["kind"] in COMPUTE for n in nodes.values()) or not isinstance(edges, list) or len(edges) > 500:
        raise ValueError("Invalid application")
    seen = set()
    for edge in edges:
        if not isinstance(edge, list) or len(edge) != 3:
            raise ValueError("Expected [source, relation, target]")
        source, relation, target = edge
        origins = {"queue"} if relation == "stored_in" else COMPUTE
        if (source == target or source not in nodes or target not in nodes or tuple(edge) in seen
                or nodes[source]["kind"] not in origins or nodes[target]["kind"] not in TARGETS.get(relation, set())):
            raise ValueError("Invalid dependency")
        seen.add(tuple(edge))


def observed(spans, nodes):
    """Only unambiguous parent-child joins count; identifiers are never returned."""
    indexed = {}
    for service, items in spans.items():
        if service not in nodes or nodes[service]["kind"] not in COMPUTE:
            continue
        for item in items:
            key = item["trace_id"], item["span_id"]
            indexed[key] = (service, item) if key not in indexed else None
    links = defaultdict(set)
    chains = defaultdict(set)
    for (trace, _), child in indexed.items():
        if not child or not child[1]["parent_id"]:
            continue
        parent = indexed.get((trace, child[1]["parent_id"]))
        if parent and parent[0] != child[0] and parent[1]["dependency"] == child[0]:
            links[parent[0], "calls", child[0]].add(trace)
            path = [child[0]]
            while parent and parent[0] not in path and parent[1]["dependency"] == path[0]:
                path.insert(0, parent[0])
                chains[tuple(path)].add(trace)
                parent = indexed.get((trace, parent[1]["parent_id"]))
    return ({k:len(v) for k,v in links.items()},
            [dict(path=list(k), trace_count=len(v)) for k,v in sorted(chains.items())])


def paths(edges, origin, reverse=False):
    """One shortest path per reachable node; direction is consumer → dependency."""
    adjacency = defaultdict(set)
    for source, _, target in edges:
        if reverse:
            source, target = target, source
        adjacency[source].add(target)
    result, pending = {origin:[origin]}, deque([origin])
    while pending:
        node = pending.popleft()
        for other in sorted(adjacency[node]):
            if other not in result:
                result[other] = result[node]+[other]
                pending.append(other)
    result.pop(origin)
    return result


def explain(package, origin, spans, tick):
    nodes = package["nodes"]
    if origin not in nodes:
        raise ValueError("Unknown symptom node")
    declared = set(map(tuple, package["edges"]))
    calls, chains = observed(spans, nodes)
    edges = []
    for edge in sorted(declared | set(calls)):
        count = calls.get(edge, 0)
        state = "observed_only" if edge not in declared else "corroborated" if count else "declared_only"
        edges.append(dict(source=edge[0], relation=edge[1], target=edge[2], status=state,
                          trace_count=count, ref=digest([package["ref"], tick, edge, count])))
    downstream = paths(declared, origin)
    dependencies = {origin, *downstream}
    affected = {k:paths(declared, k, reverse=True) for k in sorted(dependencies)}
    shared = {k:sorted({a for a,_,b in declared if b == k}) for k in sorted(dependencies)}
    return dict(origin=origin, nodes=nodes, edges=edges, dependencies=downstream, observed_paths=chains,
                potential_impact=affected, shared={k:v for k,v in shared.items() if len(v) > 1},
                trace_window_s=[tick-60, tick], package=package["ref"], authority=False)
