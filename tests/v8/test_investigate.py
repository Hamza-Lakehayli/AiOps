from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

import pytest

from ops7 import runtime
from ops8.investigate import investigate, traces


def test_original_case_filters_scope_future_and_history_and_abstains(tmp_path):
    path = tmp_path/"platform.sqlite"
    runtime.initialize(path)
    decision = dict(tick=1200, family="fulfilment_delay", state="confirmed", value=.12, count=240)
    case = dict(id="a", scope="pilot/lab", journey="checkout", family=decision["family"],
                service="fulfilment", evidence=json.dumps(dict(decision=decision)))
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO incidents(id,scope,journey,family) VALUES('a','pilot/lab','checkout','fulfilment_delay')")
        db.execute("""INSERT INTO incident_history(incident,revision,at,transition,snapshot)
                      VALUES('a',1,1201,'initial',?)""", (json.dumps(case),))
        for seq, (scope, at, available, historical) in enumerate([
                ("pilot/lab", 1190, 1192, 0), ("pilot/lab", 1191, 1201, 0),
                ("other/lab", 1192, 1194, 0), ("pilot/lab", 1193, 1195, 1),
                ("pilot/lab", 1200, 1200, 0)], 1):
            event = dict(id=str(seq), service="fulfilment", operation="process", kind="change",
                         at=datetime.fromtimestamp(at, timezone.utc).isoformat(),
                         data=dict(version=f"v{seq}", resource="deployment"))
            db.execute("""INSERT INTO outbox(seq,scope,source,event_id,service,received,payload)
                          VALUES(?,?,'s',?,'fulfilment',?,?)""", (seq, scope, str(seq), at, json.dumps(event)))
            db.execute("INSERT INTO projection VALUES(?,?,?)", (seq, available, historical))
    result = investigate(path, "a")
    assert result == investigate(path)
    assert result["finding"] == "unknown" and not result["authority"]
    changes = next(f for f in result["evidence"] if f["code"] == "recent_changes")
    assert [c["version"] for c in changes["value"]] == ["v1"]
    assert result["hypotheses"][0]["missing"]
    with pytest.raises(ValueError):
        investigate(path, "other")


def test_trace_requires_complete_chain_and_same_trace():
    spans = dict(gateway=[dict(trace_id="t", span_id="g", parent_id=None, dependency="orders")],
                 orders=[dict(trace_id="t", span_id="o", parent_id="g", dependency="payments")],
                 payments=[dict(trace_id="t", parent_id="o", result="ok", duration_ms=85),
                           dict(trace_id="other", parent_id="o", result="ok", duration_ms=5000)])
    assert traces(spans)["payment_p95_ms"] == 85
    spans["orders"][0]["parent_id"] = "unrelated"
    assert traces(spans)["successful_payment_paths"] == 0
