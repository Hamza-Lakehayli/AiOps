import io
import json

import pytest

from ops84.policy import compile_policy
from ops84.stream import Monitor, records


@pytest.fixture
def monitor():
    return Monitor(compile_policy(["knowledge/cold-start/dispatch.md"], "org/test/route/dispatch"))


def reading(i, **fields):
    event = dict(namespace="org/test/route/dispatch", service="routing", version="v3",
                 at=100, id=str(i), trace="private-trace")
    return dict(event, **fields)


def test_new_application_first_log_immediate_citation_and_no_raw_log_retention(monitor):
    result = monitor.ingest(reading(1, message="ERROR DB_ACQUIRE_TIMEOUT customer-secret"), 100)
    assert result["status"] == "symptom" and result["possible_mechanism"] is None
    assert result["signatures"][0]["document"] in result["citations"]
    assert "db_wait_ms" in result["missing"]["routing"]
    assert "customer-secret" not in repr(monitor.events)+json.dumps(result)
    assert "private-trace" not in repr(monitor.events)+json.dumps(result)
    monitor.ingest(reading(2, db_used=24, db_wait_ms=1600, cpu_ratio=.45), 101)
    output = monitor.ingest(reading(3, service="portal", version="v2", status=503), 102)
    assert output["possible_mechanism"] == "pool_pressure" and output["declared_path"] == ["portal","routing"]
    assert not output["authority"]


def test_duplicate_scope_version_future_gap_and_conflict(monitor):
    assert monitor.ingest(reading(1, db_used=24), 100)["status"] == "unknown"
    for event, reason in [(reading(1, db_used=24),"duplicate"), (reading(1, db_used=23),"id_conflict"),
                          (reading(2, namespace="other"),"scope"), (reading(2, version="v2"),"version"),
                          (reading(2, at=101),"clock"), (reading(2, at=69),"clock"),
                          (reading(2, cpu_ratio=float("nan")),"invalid_measurement")]:
        assert monitor.ingest(event, 100)["reason"] == reason
    late = monitor.ingest(reading(2, at=107, db_wait_ms=1300), 107)
    assert not late["possible_mechanism"]
    conflict = monitor.ingest(reading(3, at=110, cpu_ratio=.96, db_used=24), 110)
    assert conflict["status"] == "conflicting" and not conflict["possible_mechanism"]
    fresh = monitor.ingest(reading(4, at=171, status=200), 171)
    assert fresh["status"] == "unknown" and len(monitor.events) == 1


def test_aggregate_minimum_and_live_window(monitor):
    for i in range(19):
        r = monitor.ingest(reading(i,duration_ms=500), 100)
        assert r["status"] == "unknown"
    r = monitor.ingest(reading(19,duration_ms=500), 100)
    assert r["status"] == "symptom"
    item, = r["evidence"].values()
    assert item["count"] == 20 and item["breach"]
    assert monitor.ingest(reading(20, at=161, duration_ms=100), 161)["status"] == "unknown"


def test_oversized_or_invalid_line_does_not_kill_stream():
    lines = io.BytesIO(b"z"*40+b'\ninvalid\n{"id":1}\n{"id":2}')
    assert list(records(lines, 12)) == [None,None,{"id":1},{"id":2}]


def test_other_request_and_unknown_message_cannot_supply_a_missing_wait(monitor):
    monitor.ingest(reading(1, trace="other", db_wait_ms=1800), 100)
    result = monitor.ingest(reading(2, db_used=24, message="arbitrary message", at="1970-01-01T00:01:40Z"), 100)
    assert result["unmatched_log"] and "db_wait_ms" in result["missing"]["routing"]
    assert result["status"] == "unknown" and not result["possible_mechanism"]


def test_follow_ignores_existing_history_and_buffers_partial_line(tmp_path, monkeypatch):
    path = tmp_path/"live.jsonl"
    path.write_bytes(b'{"old":true}\n')
    additions = iter([b'{"new":', b'true}\n'])
    def append(_):
        with path.open("ab") as stream:
            stream.write(next(additions))
    monkeypatch.setattr("ops84.stream.time.sleep", append)
    with path.open("rb") as stream:
        assert next(records(stream, 100, True)) == {"new":True}
