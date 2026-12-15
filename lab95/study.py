"""Synthetic late-span comparison. The investigator never receives the scenario label."""

import argparse
from collections import Counter
from copy import deepcopy
from importlib.metadata import version
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import TypedDict

from lab7 import evidence
from ops7.profile import ROOT
from ops86.monitor import Monitor
from ops87.onboard import compile_documents
from ops87.otel import normalize
from ops95.investigation import check


DOC = ROOT/"knowledge/transfer/catalog.md"
STUDY = ROOT/"artifacts/demo/v95/investigation01"
PUBLISHED = ROOT/"docs/evidence/v95-investigation01.json"
EXPECTED = dict(high="supported",low="opposed",missing="abstain",parent="abstain",
                trace="abstain",interval="abstain",late="abstain",undeclared="abstain")


def inputs():
    return dict(code=evidence.code("lab95.study","ops95.investigation","ops86.monitor","ops86.guidance",
                                   "ops87.signals","ops87.otel","ops87.onboard","ops88.agents","ops92.envelope"),
                document=evidence.digest(DOC),plan=evidence.digest(ROOT/"docs/plans/v95-investigation.md"),
                langgraph=version("langgraph"),repeats=10)


def packet(policy,service,end,span_id,trace=1,parent=None,duration=520,wait=None):
    attrs = [dict(key=k,value=dict(stringValue=v)) for k,v in (
        ("service.namespace",policy["namespace"]),("service.name",service),
        ("service.version",policy["nodes"][service]["version"]))]
    span = dict(traceId=f"{trace:032x}",spanId=f"{span_id:016x}",kind=2,
                startTimeUnixNano=str(end*10**9-duration*10**6),endTimeUnixNano=str(end*10**9))
    if parent:
        span["parentSpanId"] = f"{parent:016x}"
    if wait is not None:
        span["attributes"] = [dict(key="aiops.db.lock_wait_ms",value=dict(doubleValue=wait))]
    return dict(resourceSpans=[dict(resource=dict(attributes=attrs),scopeSpans=[dict(spans=[span])])])


def ingest(m,app,body):
    (event,span,wait), = normalize(app.policy,"traces",body,m.clock())
    result = m.ingest(app,event,span=span,lock_wait=wait)
    if result["status"]=="rejected":
        raise ValueError("Fixture rejected")
    return app.graph.spans[span["key"]]


def fixture(home,label,i):
    policy = compile_documents([DOC],"trial/lab/web/demo")
    if label=="undeclared":
        policy["edges"] = []
    now = 1200
    m = Monitor(home,18950,lambda:now)
    m.register("demo","Demo",None,policy)
    app = m.apps["demo"]
    app.learner.clock = app.learner.journal.clock = m.clock
    ingest(m,app,packet(policy,"storefront",1199,1,trace=10))
    root = ingest(m,app,packet(policy,"storefront",1200,2))
    case = deepcopy(next(iter(m.active.values())))
    now += 1
    child = ingest(m,app,packet(policy,"catalog",1200,3,trace=2 if label=="trace" else 1,
        parent=99 if label=="parent" else 2,duration=550 if label=="interval" else 410+i,
        wait=None if label=="missing" else 50+i if label=="low" else 205+i))
    return dict(case=case,policy=policy,spans=app.graph.spans,child=child,
                now=1231 if label=="late" else now),[root["event"],child["event"]]


class State(TypedDict):
    request: dict
    result: dict | None


def graph_runner():
    from langgraph.graph import END,START,StateGraph
    graph = StateGraph(State)
    graph.add_node("read",lambda state:dict(result=check(**state["request"])))
    graph.add_edge(START,"read")
    graph.add_edge("read",END)
    compiled = graph.compile()
    return lambda request:compiled.invoke(dict(request=request,result=None))["result"]


def baseline(request):
    candidates = request["case"]["inquiry"]["candidates"]
    for item in candidates:
        if item["cause"]=="relation_lock" and item["state"] in ("supported","opposed"):
            return dict(state=item["state"])
    return None


def build(_stage):
    runners = dict(initial=baseline,direct=lambda request:check(**request),graph=graph_runner())
    totals = {name:Counter(correct=0,errors=0,cited=0,abstain=0,supported=0,opposed=0,
                           unjustified=0) for name in runners}
    timings = {name:[] for name in runners}
    with TemporaryDirectory() as tmp:
        for i in range(10):
            for label,expected in EXPECTED.items():
                request,events = fixture(Path(tmp)/f"{label}-{i}",label,i)
                for name,runner in runners.items():
                    start = perf_counter_ns()
                    result = runner(request)
                    timings[name].append((perf_counter_ns()-start)/1e6)
                    outcome = result["state"] if result else "abstain"
                    counts = totals[name]
                    counts[outcome] += 1
                    counts["correct" if outcome==expected else "errors"] += 1
                    if result:
                        counts["unjustified"] += outcome!=expected
                        counts["cited"] += (result.get("events")==events and bool(result.get("documents"))
                                             and all(k in request["policy"]["references"] for k in result["documents"]))
    for name,values in timings.items():
        totals[name]["p95_ms"] = round(sorted(values)[ceil(.95*len(values))-1],6)
    qualified = all(totals[k]["correct"]==80 and totals[k]["cited"]==20 for k in ("direct","graph"))
    return dict(synthetic=True,trials=80,answerable=20,controls=60,arms=totals,
                decision="local_read_only" if qualified else "hold",authority=False)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command",choices=["run","verify"])
    args = parser.parse_args()
    if args.command=="run":
        print(evidence.publish(STUDY,inputs(),build))
    else:
        seal = evidence.verify(STUDY,inputs())
        if evidence.read(PUBLISHED)!=dict(seal=seal,report=evidence.read(STUDY/"report.json")):
            raise ValueError("Publication mismatch")
        print(seal)
