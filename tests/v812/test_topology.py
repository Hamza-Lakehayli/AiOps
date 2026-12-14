from pathlib import Path
import time
from unittest.mock import Mock

import pytest

from lab81.evaluate import fixture
from ops8 import advisor
from ops81 import memory, retrieve
from ops811 import library
from ops812 import context, graph

SHOP = Path(__file__).resolve().parents[2]/"knowledge/shop/application.json"


def deployed(tmp_path):
    ref = library.stage(tmp_path, SHOP)
    library.review(tmp_path, ref, "approve")
    return library.read(tmp_path, "pilot/lab/checkout/shop", time.time())


def span(trace, sid, parent, dependency):
    return dict(trace_id=trace, span_id=sid, parent_id=parent, dependency=dependency)


def test_shared_database_and_queue_are_not_invented_spans(tmp_path):
    package = deployed(tmp_path)
    view = graph.explain(package, "fulfilment", {}, 100)
    assert view["dependencies"]["jobs"] == ["fulfilment", "jobs"]
    assert view["shared"]["orders-db"] == ["fulfilment", "jobs", "orders"]
    assert view["potential_impact"]["orders-db"]["gateway"] == ["orders-db", "orders", "gateway"]
    assert all(edge["status"] == "declared_only" for edge in view["edges"])
    assert "payments" not in view["dependencies"]


def test_disconnected_traces_never_support_a_complete_path(tmp_path):
    package = deployed(tmp_path)
    spans = dict(gateway=[span("a","g",None,"orders")],
                 orders=[span("a","o","g","payments"), span("b","o","none","payments")],
                 payments=[span("b","p","o","payments")])
    view = graph.explain(package, "gateway", spans, 100)
    assert len(view["observed_paths"]) == 2
    assert not any(len(p["path"]) == 3 for p in view["observed_paths"])
    spans["payments"].append(span("a","p","o","payments"))
    view = graph.explain(package, "gateway", spans, 100)
    assert dict(path=["gateway","orders","payments"], trace_count=1) in view["observed_paths"]
    spans["gateway"].append(span("a","g",None,"orders"))
    assert not any(len(p["path"]) == 3 for p in graph.explain(package, "gateway", spans, 100)["observed_paths"])


def test_other_application_drift_cycles_and_orphans():
    nodes = {k:dict(kind="service", version="v4") for k in ("a","b","c")}
    edges = [["a","calls","b"], ["b","calls","a"]]
    graph.validate(nodes, edges)
    assert graph.paths(edges, "a") == {"b":["a","b"]}
    for invalid in (["a","calls","unknown"], ["a","writes","b"], edges[0]):
        with pytest.raises(ValueError):
            graph.validate(nodes, edges+[invalid])
    spans = {"c":[span("a","child","root","a")], "a":[span("a","root",None,"c")]}
    result = graph.explain(dict(nodes=nodes, edges=edges, ref="test"), "a", spans, 100)
    assert any(e["target"] == "c" and e["status"] == "observed_only" for e in result["edges"])
    assert "c" not in result["dependencies"]


def test_version_gate_and_document_privacy(tmp_path, monkeypatch):
    package = deployed(tmp_path)
    for ref in memory.put(tmp_path, memory.guide_documents()):
        memory.review(tmp_path, ref, "approve")
    case = fixture(2, time.time())
    releases = dict.fromkeys(("gateway", "payments", "orders", "fulfilment"), "v1")
    windows = {60:dict(spans={}, metrics={})}
    for bad in ({}, dict(releases, payments="v2")):
        assert context.enrich(tmp_path, case, bad, windows)["status"] == "unknown_or_mismatched_release"
    case["application_context"] = context.enrich(tmp_path, case, releases, windows)
    case["knowledge"] = retrieve.retrieve(tmp_path, case)
    model = Mock(return_value=("connected", '{"reference":"R1"}'))
    monkeypatch.setattr(advisor.nvidia, "chat", model)
    reply = advisor.advise(case)
    passage = library.resolve(package, reply["passage"])
    assert passage["file"] == "payments.md" and not reply["path_corroborated"]
    assert not reply["authority"]
    assert all(s not in str(model.call_args) for s in (passage["text"], "payments.md", package["ref"], "1400"))
