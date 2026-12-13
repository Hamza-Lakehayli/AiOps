"""Isolated V8.1 retrieval fixtures. Never add a fixture to an operator library."""

import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from lab7 import evidence
from ops8.advisor import advise
from ops81 import memory
from ops81.retrieve import retrieve

# Independently specified relevance cases. Inputs are supported signal codes, not causes.
CASES = (
    ("fulfilment_delay", "queue_pressure", "fulfilment", "net_jobs", 82, "fifo-flow"),
    ("fulfilment_delay", "queue_pressure", "fulfilment", "queue_depth", 320, "fifo-head"),
    ("checkout_latency", "payment_latency", "payments", "p95_ms", 1400, "pay-tail"),
    ("checkout_latency", "payment_latency", "checkout", "linked_spans", {}, "pay-path"),
    ("checkout_errors", "gateway_only_errors", "gateway", "failed_spans", {"errors":8, "total":56}, "edge-errors"),
)


def fixture(index, cutoff):
    family, finding, service, code, value, _ = CASES[index]
    services = {"fulfilment_delay":["fulfilment"], "checkout_latency":["gateway","orders","payments"],
                "checkout_errors":["gateway","orders"]}[family]
    return dict(scope="pilot/lab", journey="checkout", family=family, incident="fixture",
                versions=dict.fromkeys(services, "v1"), cutoff=cutoff, finding=finding,
                evidence=[dict(id="sample", service=service, code=code, value=value, from_s=cutoff-60, until_s=cutoff)],
                hypotheses=[dict(code=finding, status="supported", support=["sample"], missing=[], contradictions=[])])


def rank_memory(home, method):
    """Same finding and signal, different severity. Insert the distractor last."""
    ranks = []
    scenarios = [(0, "rapid_growth", "gradual_growth"), (1, "deep_queue", "moderate_queue"),
                 (2, "long_payment", "elevated_payment"), (4, "frequent_failure", "sporadic_failure")]
    for i, relevant, distractor in scenarios:
        case = fixture(i, time.time())
        records = []
        for tag in (relevant, distractor):
            source = memory.digest(["fixture", i, tag])
            records.append(dict(key="case-"+source, revision=1, kind="incident", scope=case["scope"],
                                journey=case["journey"], family=case["family"], finding=case["finding"],
                                versions=case["versions"], source=source, resolved_at=case["cutoff"]-120,
                                observations=[case["evidence"][0]["code"]], tags=[tag],
                                outcome="recovery_observed", seconds_to_recovery=90))
        refs = memory.put(home, records)
        for ref in refs:
            memory.review(home, ref, "approve")
        case["cutoff"] = time.time()
        hits = retrieve(home, case, method=method)["incidents"]
        ranked = [h["ref"] for h in hits]
        if set(ranked) != set(refs):
            raise ValueError("Unexpected precedent set")
        ranks.append(ranked.index(refs[0])+1)
    return dict(queries=len(ranks), top1=ranks.count(1), reciprocal_rank=sum(1/r for r in ranks)/len(ranks))


def benchmark(home, method):
    refs = memory.put(home, memory.guide_documents())
    counts = Counter()
    before = time.time()
    for i in range(len(CASES)):
        if retrieve(home, fixture(i, before))["runbooks"]:
            raise ValueError("Unreviewed document escaped")
        counts["draft_excluded"] += 1
    for ref in refs:
        memory.review(home, ref, "approve")
    now = time.time()
    for i, spec in enumerate(CASES):
        case = fixture(i, now)
        response = retrieve(home, case, method=method)
        counts[response["method"]] += 1
        counts["queries"] += 1
        if response["runbooks"] and response["runbooks"][0]["key"] == spec[-1]:
            counts["top1"] += 1
        for field, value in (("scope", "elsewhere/lab"), ("journey", "reporting"),
                             ("cutoff", before-1), ("versions", dict.fromkeys(case["versions"], "v2")),
                             ("versions", {}), ("finding", "unknown")):
            changed = dict(case, **{field:value})
            if retrieve(home, changed)["runbooks"]:
                raise ValueError("Disallowed retrieval")
            counts["negative_controls"] += 1
        for key in ("missing", "contradictions"):
            altered = deepcopy(case)
            altered["hypotheses"][0][key].append("conflict")
            if retrieve(home, altered)["runbooks"]:
                raise ValueError("Unsupported hypothesis")
            counts["negative_controls"] += 1
    for ref in refs:
        memory.review(home, ref, "withdraw")
    for i in range(len(CASES)):
        if retrieve(home, fixture(i, time.time()))["runbooks"]:
            raise ValueError("Withdrawn article escaped")
        counts["withdrawal_excluded"] += 1
    return dict(**counts, memory=rank_memory(home, method))


def run(method):
    with TemporaryDirectory() as temp:
        result = benchmark(Path(temp), method)
    return dict(source="synthetic_signal_compatibility", method=method, results=result,
                code=evidence.code("lab81.evaluate", "lab81.archive", "ops81.catalog", "ops81.memory",
                                   "ops81.retrieve", "ops8.investigate", "ops8.advisor", "ops8.nvidia",
                                   "logml.embeddings"), authority=False)


def demo(provider, method):
    with TemporaryDirectory() as temp:
        home = Path(temp)
        for ref in memory.put(home, memory.guide_documents()):
            memory.review(home, ref, "approve")
        case = fixture(0, time.time())
        case["knowledge"] = retrieve(home, case, method=method)
        case["advisor"] = advise(case, provider)
        return dict(source="synthetic_demo", case=case, authority=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["check", "demo"])
    parser.add_argument("--retrieval", choices=["lexical", "hybrid"], default="lexical")
    parser.add_argument("--advisor", choices=["off", "local", "nvidia"], default="nvidia")
    args = parser.parse_args()
    result = run(args.retrieval) if args.command == "check" else demo(args.advisor, args.retrieval)
    print(json.dumps(result, indent=2, ensure_ascii=False))
