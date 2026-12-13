from contextlib import closing
import json
import sqlite3
from time import time
from unittest.mock import Mock

import pytest

from lab81.evaluate import fixture
from ops8 import advisor
from ops8.investigate import versions
from ops7 import store
from ops81 import memory, retrieve


def install(home):
    for ref in memory.put(home, memory.guide_documents()):
        memory.review(home, ref, "approve")


def prior(case, uid, tags):
    source = memory.digest([case["scope"], case["journey"], uid])
    return dict(kind="incident", scope=case["scope"], journey=case["journey"], family=case["family"],
                finding=case["finding"], versions=case["versions"], source=source, key="case-"+source,
                revision=1, observations=["net_jobs"], tags=tags, resolved_at=case["cutoff"]-50,
                seconds_to_recovery=240, outcome="recovery_observed")


def test_review_time_supersession_and_withdrawal(tmp_path, monkeypatch):
    clock = [100]
    monkeypatch.setattr(memory.time, "time", lambda:clock[0])
    doc = next(memory.guide_documents())
    a,b = memory.put(tmp_path, [doc, dict(doc, revision=2)])
    clock[0] = 200
    memory.review(tmp_path, a, "approve")
    clock[0] = 300
    memory.review(tmp_path, b, "approve")
    clock[0] = 400
    memory.review(tmp_path, b, "withdraw")
    assert not memory.documents(tmp_path, 199)
    assert memory.documents(tmp_path, 250)[0]["ref"] == a
    assert memory.documents(tmp_path, 350)[0]["ref"] == b
    assert not memory.documents(tmp_path, 400)
    with pytest.raises(ValueError):
        memory.review(tmp_path, b, "approve")


def test_scope_and_version_excluded_before_vectorization(tmp_path, monkeypatch):
    install(tmp_path)
    case = fixture(0, time())
    encode = Mock(side_effect=AssertionError("ineligible text reached encoder"))
    monkeypatch.setattr(retrieve, "semantic", encode)
    for change in ({"scope":"other"}, {"journey":"reporting"}, {"versions":{"fulfilment":"v2"}},
                   {"versions":{}}, {"cutoff":1}, {"finding":"unknown"}):
        assert not retrieve.retrieve(tmp_path, dict(case, **change), method="hybrid")["runbooks"]
    encode.assert_not_called()
    monkeypatch.setattr(retrieve, "semantic", Mock(side_effect=RuntimeError("device unavailable")))
    assert retrieve.retrieve(tmp_path, case, method="hybrid")["method"] == "lexical_fallback"


def test_self_future_and_unreviewed_cases_are_hidden_and_similar_cases_rank_first(tmp_path):
    case = fixture(0, time())
    docs = [prior(case, name, ["rapid_growth"]) for name in ("same", "fixture", "draft", "future")]
    docs[-1]["resolved_at"] = case["cutoff"]+90
    docs.append(prior(case, "different", ["gradual_growth"]))
    refs = memory.put(tmp_path, docs)
    for i in (0, 1, 3, 4):
        memory.review(tmp_path, refs[i], "approve")
    case["cutoff"] = time()
    matches = retrieve.retrieve(tmp_path, case)["incidents"]
    assert [m["ref"] for m in matches] == [refs[0], refs[4]]


def test_provider_default_and_citations_are_bound_to_current_evidence(tmp_path, monkeypatch):
    install(tmp_path)
    case = fixture(0, time())
    ref = memory.put(tmp_path, [prior(case, "secret-case", ["rapid_growth"])])[0]
    memory.review(tmp_path, ref, "approve")
    case["cutoff"] = time()
    case["knowledge"] = retrieve.retrieve(tmp_path, case)
    cloud = Mock(return_value=("connected", '{"reference":"R1"}'))
    local = Mock(return_value='{"reference":"R1"}')
    monkeypatch.setattr(advisor.nvidia, "chat", cloud)
    monkeypatch.setattr(advisor, "local", local)
    answer = advisor.advise(case)
    assert answer["provider"] == "nvidia" and answer["precedent"] == ref
    assert answer["references"] == ["sample"] and not answer["authority"]
    local.assert_not_called()
    message = json.dumps(cloud.call_args.args)
    assert "prior_recovery" in message
    assert all(s not in message for s in ("secret-case", ref, "sample", answer["runbook"], "82"))
    assert advisor.advise(case, "local")["provider"] == "ollama"
    cloud.assert_called_once()
    cloud.return_value = "connected", '{"reference":"R2"}'
    assert advisor.advise(case)["status"] == "invalid_response"
    case["knowledge"]["runbooks"][0]["ref"] = "forged"
    assert advisor.advise(case)["status"] == "no_approved_check"


def test_changed_article_does_not_reach_advisor(tmp_path, monkeypatch):
    install(tmp_path)
    with closing(sqlite3.connect(memory.store(tmp_path))) as db, db:
        db.execute("UPDATE documents SET body='{}' WHERE name='fifo-flow'")
    case = fixture(0, time())
    case["knowledge"] = retrieve.retrieve(tmp_path, case)
    assert case["knowledge"]["status"] == "library_unavailable"
    provider = Mock()
    monkeypatch.setattr(advisor.nvidia, "chat", provider)
    assert advisor.advise(case)["status"] == "no_approved_check"
    provider.assert_not_called()


def test_deployment_outlives_window_but_late_or_future_versions_do_not_replace_it(tmp_path):
    path = tmp_path/"platform.sqlite"
    store.initialize(path)
    with store.connect(path, write=True) as db:
        for seq, (at, received, available, historical) in enumerate([
                ("00:00:01", 1, 2, 0), ("00:30:00", 1800, 1801, 1),
                ("00:31:39", 1899, 1901, 0), ("00:31:41", 1899, 1900, 0)], 1):
            event = dict(service="fulfilment", operation="process", kind="change", at=f"1970-01-01T{at}Z",
                         data=dict(resource="deployment", version=f"v{seq}"))
            db.execute("""INSERT INTO outbox(seq,scope,source,event_id,service,received,payload)
                          VALUES(?,'pilot/lab','s',?,'fulfilment',?,?)""", (seq, str(seq), received, json.dumps(event)))
            db.execute("INSERT INTO projection VALUES(?,?,?)", (seq, available, historical))
        assert versions(db, "queue_pressure", 1900) == {"fulfilment":"v1"}
        assert versions(db, "queue_pressure", 1901) == {"fulfilment":"v3"}
        assert versions(db, "queue_pressure", 1902) == {"fulfilment":"v4"}
