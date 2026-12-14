from copy import deepcopy
import json
from unittest.mock import Mock

import httpx
import pytest

from lab82 import evaluate, scenarios
from ops82 import assistant, investigate, probes
from ops82.rank import rank


def test_http_concurrency_and_deployment_are_not_evidence_of_database_or_leak():
    case, data = scenarios.sample("authorization", 19)
    result = investigate.diagnose(case, data, "off")
    assert result["immediate"] == "payment_latency"
    db = next(c for c in result["alternatives"] if c["code"] == "payment_pool")
    assert db["status"] == "insufficient" and result["underlying_trigger"] == "unverified"
    assert "payment_pool" not in result["ranking"]


def test_stale_future_mismatched_and_duplicate_diagnostics():
    case, data = scenarios.sample("pool", 21)
    meta = dict(scope="pilot/lab", journey="checkout", service="payments", version="v1", incident="fixture")
    rows = [dict(at=t, available=t+2, db_used=50, db_limit=50, db_wait_ms=1500) for t in (3580,3585,3590)]
    rows.append(dict(rows[0], at=3599, available=3601))
    accepted = probes.supplemental(case, data["versions"], dict(meta, samples=rows))
    assert len(accepted) == 3 and not probes.sustained(accepted, 3610, "db_used")
    for key in ("scope", "journey", "service", "version", "incident"):
        with pytest.raises(ValueError):
            probes.supplemental(case, data["versions"], dict(meta, samples=rows, **{key:"wrong"}))
    with pytest.raises(ValueError):
        probes.supplemental(case, data["versions"], dict(meta, samples=rows+rows[:1]))


def test_conflict_or_broken_path_must_abstain_even_with_model(monkeypatch):
    selection = Mock(return_value=("connected", '{"ranking":["payment_cpu"],"tool":"resource_overlap"}'))
    monkeypatch.setattr(assistant.nvidia, "chat", selection)
    for scenario in ("ambiguous", "broken_trace"):
        result = investigate.diagnose(*scenarios.sample(scenario, 7))
        assert result["immediate"] == "unknown" and result["advisor"]["status"] == "rejected"
    assert not result["authority"]


def test_provider_only_gets_predicates_and_failure_preserves_local_result(monkeypatch):
    case, data = scenarios.sample("pool", 4)
    case["untrusted"] = "secret"
    model = Mock(return_value=("connected", '{"ranking":["payment_pool"],"tool":"resource_overlap"}'))
    monkeypatch.setattr(assistant.nvidia, "chat", model)
    report = investigate.diagnose(case, data)
    assert report["immediate"] == "payment_pool" and report["advisor"]["status"] == "validated"
    payload = json.dumps(model.call_args.args)
    assert not any(x in payload for x in ("secret", "fixture", "db_wait_ms", "ranking_score", "3600"))
    assert data["facts"]["db_pool"]["id"] not in payload
    model.return_value = ("connected", '{"ranking":["payment_pool"],"tool":"run_command"}')
    assert investigate.diagnose(case, data)["advisor"]["status"] == "rejected"
    monkeypatch.setattr(assistant.advisor, "local", Mock(side_effect=httpx.ReadTimeout("example")))
    fallback = investigate.diagnose(case, data, "local")
    assert fallback["advisor"]["status"] == "timeout" and fallback["ranking"] == rank(case, data)["ranking"]


def test_forged_citations_and_changed_values_refused():
    report = investigate.diagnose(*scenarios.sample("surge", 7), provider="off")
    for mutate in (lambda r:r["alternatives"][0]["tests"][0].update(reference="made-up"),
                   lambda r:r["observations"][-1].update(value=123), lambda r:r.update(authority=True)):
        modified = deepcopy(report)
        mutate(modified)
        with pytest.raises(ValueError):
            investigate.verify(modified)


def test_no_fallback_credit_for_a_failed_model_or_missing_measurements():
    rows = [dict(target="payment_pool", model=None, final=["payment_pool"]),
            dict(target=None, model=None, final=[])]
    assert evaluate.summarize(rows, "final")["top1"] == 1
    score = evaluate.summarize(rows, "model")
    assert score["top1"] == 0 and score["counts"]["abstained"] == 0
    case, data = scenarios.sample("slow_worker", 6)
    data["facts"]["baseline_worker"]["value"]["completions"] = None
    assert not rank(case, data)["ranking"]


def test_inclusive_trace_durations_are_not_summed():
    def event(service, parent, dependency, ms):
        return dict(trace_id="t", span_id=service, parent_id=parent, dependency=dependency,
                    duration_ms=ms, result="ok")
    spans = dict(gateway=[event("g", None, "orders", 2000)], orders=[event("o","g","payments",1800)],
                 payments=[event("p","o","payments",1500)])
    assert probes.request_paths(spans)["median_shares"] == dict(gateway=.1, orders=.15, payments=.75)
    spans["orders"].append(spans["orders"][0])
    assert not probes.request_paths(spans)["median_shares"]
