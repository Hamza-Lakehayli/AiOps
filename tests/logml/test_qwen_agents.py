import pytest

pytest.importorskip("langchain_ollama")
pytest.importorskip("langgraph")

from logml.qwen_agents import Decision, Ranking, build_graph, citation_schema, run_graph
from logml.qwen_inputs import LogEvent


def test_only_ranked_causal_log_can_support_warning():
    def rank(payload):
        assert list(payload) == ["counts_30m", "counts_5m", "logs"]
        assert [row["id"] for row in payload["logs"]] == ["L01"]
        return {"evidence": [{"id": "L01", "reason": "Queue rising"}]}

    state = {"location": "node", "tick": 1800, "events": (
        LogEvent("bgl:123", 1799, "node", "WARNING", "APP", "queue rising"),
        LogEvent("bgl:124", 1800, "node", "ERROR", "APP", "future"),
    )}
    for evidence, status in ((["L01"], "valid"), ([], "invalid"), (["L02"], "invalid")):
        graph = build_graph(rank, lambda _: dict(decision="warn", evidence=evidence, reason="Trend"))
        result = run_graph(graph, state)
        assert result["status"] == status
        if status == "valid":
            assert result["evidence"][0]["event_id"] == "bgl:123"


def test_cancellation_between_model_roles_skips_second_call():
    cancelled = False

    def rank(_):
        nonlocal cancelled
        cancelled = True
        return {"evidence": []}

    graph = build_graph(rank, lambda _: pytest.fail("Stopped run must not invoke the decision agent"))
    result = run_graph(graph, dict(location="node", tick=1800, cancelled=lambda: cancelled,
                                   events=(LogEvent("a", 1790, "node", "INFO", "APP", "data"),)))
    assert result["status"] == "cancelled"


def test_citation_schema_limits_roles_and_diagnostics_reject_uncited_warning():
    assert citation_schema(Ranking, ["L01"])["$defs"]["RankedLine"]["properties"]["id"]["enum"] == ["L01"]
    assert citation_schema(Decision, [])["properties"]["evidence"]["maxItems"] == 0
    state = dict(location="node", tick=1800,
                 events=(LogEvent("a", 1790, "node", "INFO", "APP", "data"),))
    for claimed, expected in (([], "missing_evidence"), (["L01"], "not_ranked"), (["L02"], "unknown_id")):
        graph = build_graph(lambda _: {"evidence": []},
                            lambda _: dict(decision="warn", evidence=claimed, reason="Signal"))
        result = run_graph(graph, state)
        assert (result["status"], result["stage"], result["rejection"]) == ("invalid", "decision", expected)


@pytest.mark.parametrize(("ranking", "reason"), [
    ({}, "schema"),
    ({"evidence": [{"id": "L01", "reason": "same"}] * 2}, "duplicate_id"),
    ({"evidence": [{"id": "L02", "reason": "unknown"}]}, "unknown_id"),
])
def test_rank_rejection_prevents_decision(ranking, reason):
    graph = build_graph(lambda _: ranking, lambda _: pytest.fail("Invalid ranking reached decision"))
    result = run_graph(graph, dict(location="node", tick=1800,
                                   events=(LogEvent("a", 1790, "node", "INFO", "APP", "data"),)))
    assert (result["status"], result["stage"], result["rejection"]) == ("invalid", "rank", reason)


def test_decision_rejects_repeated_ranked_citations():
    graph = build_graph(lambda _: {"evidence": [{"id": "L01", "reason": "Signal"}]},
                        lambda _: {"decision": "warn", "evidence": ["L01", "L01"], "reason": "Signal"})
    result = run_graph(graph, dict(location="node", tick=1800,
                                   events=(LogEvent("a", 1790, "node", "INFO", "APP", "data"),)))
    assert (result["status"], result["stage"], result["rejection"]) == ("invalid", "decision", "duplicate_id")
