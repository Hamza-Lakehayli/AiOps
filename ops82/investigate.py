"""Read-only incident investigation. Outputs local measurements and constrained hypotheses."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from time import monotonic

from ops7.profile import load_profile
from ops81.memory import digest
from ops812.context import citations
from .assistant import FOLLOW_UP, follow_up, rerank
from .probes import collect_case
from .rank import rank

GUIDES = {"payment_latency":"pay-tail", "payment_cpu":"pay-tail", "payment_pool":"pay-tail",
          "gateway_failure":"edge-errors", "demand_surge":"fifo-flow", "worker_slowdown":"fifo-head"}


def diagnose(case, probes, provider="nvidia"):
    assessment = rank(case, probes)
    model = rerank(case, assessment, provider)
    # An explicit model abstention remains an abstention. Errors retain local evidence.
    assists = model["status"] == "validated"
    ranking = model["ranking"] if assists else assessment["ranking"]
    leading = ranking[0] if ranking else "unknown"
    tool = model["tool"] if assists else FOLLOW_UP[case["family"]][0]
    finding = next(f for f in case["evidence"] if f["code"] == case["family"])
    changes = next(f for f in case["evidence"] if f["code"] == "recent_changes")
    context = case.get("application_context", {})
    knowledge = case.get("knowledge", {})
    guide = GUIDES.get(leading)
    links = citations(case, guide) if guide else {}
    runbooks = [r["ref"] for r in knowledge.get("runbooks", []) if r["key"] == guide]
    timeline = [dict(at=probes["onset"], event="onset", reference=finding["id"]),
                dict(at=probes["cutoff"], event="confirmation", reference=finding["id"])]
    timeline.extend(dict(at=c["at"], event="change", service=c["service"], reference=changes["id"])
                    for c in changes["value"])
    reason = assessment["reason"]
    if assists and not ranking and assessment["ranking"]:
        reason = "model_abstention"
    confidence = ("abstain" if leading == "unknown" else "location_only" if leading in
                  ("payment_latency", "order_latency", "gateway_latency", "gateway_failure",
                   "order_failure", "payment_failure") else "mechanism_supported")
    report = dict(scope=case["scope"], journey=case["journey"], incident=case["incident"],
                  authority=False, impact=finding, timeline=sorted(timeline, key=lambda e:e["at"]),
                  cutoff=probes["cutoff"], versions=probes["versions"], location=assessment["location"],
                  immediate=leading, underlying_trigger="unverified", reason=reason, confidence=confidence,
                  ranking=ranking, deterministic=assessment["ranking"], advisor=model,
                  alternatives=assessment["candidates"], tools=probes["tools"],
                  follow_up=follow_up(case, probes, tool, leading),
                  observations=case["evidence"]+list(probes["facts"].values()),
                  documentation=context.get("documentation", {}), topology=context.get("topology", {}),
                  context_status=context.get("status", "off"), knowledge=knowledge, runbooks=runbooks, **links)
    verify(report)
    return report


def verify(report):
    refs = {f["id"] for f in report["observations"]}
    hypotheses = {c["code"]:c for c in report["alternatives"]}
    tests = [t for c in hypotheses.values() for t in c["tests"]]
    passages = {p["citation"] for p in report["documentation"].get("hits", [])}
    edges = {e["ref"] for e in report["topology"].get("edges", []) if e["status"] == "corroborated"}
    for f in report["observations"]:
        if "source" not in f:
            identity = [report["scope"], report["journey"], report["incident"], f["until_s"],
                        f["service"], f["code"], f["until_s"]-f["from_s"], f["value"]]
            expected = sha256(json.dumps(identity, sort_keys=True, allow_nan=False).encode()).hexdigest()[:20]
        else:
            expected = digest([report["scope"], report["journey"], report["incident"], f["until_s"],
                               f["tool"], f["code"], f["source"], f["value"]])[:24]
        if expected != f["id"]:
            raise ValueError("Changed measurement")
    ranking = report["ranking"]
    if (report["authority"] or report["follow_up"]["authority"] or report["underlying_trigger"] != "unverified"
            or report["impact"] not in report["observations"]
            or report["follow_up"]["tool"] not in FOLLOW_UP[report["impact"]["code"]]
            or len(refs) != len(report["observations"])
            or any(f["until_s"] > report["cutoff"] for f in report["observations"])
            or any(t["reference"] not in refs for t in tests)
            or any(t["reference"] not in refs or t["at"] > report["cutoff"] for t in report["timeline"])
            or not set(report["follow_up"]["references"]) <= refs
            or report["immediate"] != next(iter(ranking), "unknown")
            or len(set(ranking)) != len(ranking) or not set(ranking) <= set(report["deterministic"])
            or any(k not in hypotheses or hypotheses[k]["status"] != "supported"
                   or any(t["result"] != "support" for t in hypotheses[k]["tests"]) for k in ranking)
            or report.get("passage") and report["passage"] not in passages
            or not set(report.get("observed_edges", [])) <= edges
            or not set(report["runbooks"]) <= {r["ref"] for r in report["knowledge"].get("runbooks", [])}):
        raise ValueError("Unverified investigation")
    return len(tests)+len(report["timeline"])+len(report["follow_up"]["references"])


def run(home, uid=None, provider="nvidia", mode="initial", method="lexical", diagnostics=None):
    start = monotonic()
    case, probes = collect_case(home/"platform.sqlite", uid, home, mode, method, diagnostics)
    report = diagnose(case, probes, provider)
    report["elapsed_s"] = round(monotonic()-start, 3)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--incident")
    parser.add_argument("--advisor", choices=["nvidia", "local", "off"], default="nvidia")
    parser.add_argument("--knowledge", choices=["initial", "current", "off"], default="initial")
    parser.add_argument("--retrieval", choices=["lexical", "hybrid"], default="lexical")
    parser.add_argument("--diagnostics", type=Path)
    args = parser.parse_args()
    try:
        supplement = None
        if args.diagnostics:
            with args.diagnostics.open("rb") as stream:
                raw = stream.read(65537)
            if len(raw) > 65536:
                raise ValueError("Oversized diagnostics")
            supplement = json.loads(raw)
        result = run(load_profile().home, args.incident, args.advisor, args.knowledge, args.retrieval, supplement)
    except (ValueError, KeyError, IndexError, TypeError, OSError, sqlite3.Error):
        parser.exit(1, "Investigation unavailable. Verify the profile, incident and diagnostic sample boundaries.\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
