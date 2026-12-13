from datetime import datetime, timezone
from uuid import uuid4

import pytest

from ops7.contracts import Batch
from ops7.identity import authorize, identify
from ops7.profile import digest


def test_all_signals_and_authority():
    now = datetime.now(timezone.utc)
    common = dict(service="fulfilment", instance="worker-a", operation="process",
                  at=now.isoformat().replace("+00:00", "Z"))
    signals = {
        "log": dict(level="info", code="started"),
        "metric": dict(name="queue_depth", value=5, unit="jobs", interval_s=5),
        "span": dict(trace_id=uuid4().hex, span_id=uuid4().hex, parent_id=None,
                     dependency="orders", duration_ms=17, result="ok"),
        "business": dict(transaction_ref=uuid4().hex, stage="completed", result="ok", elapsed_ms=10),
        "change": dict(version="v1", resource="deployment"),
    }
    events = [dict(common, id=str(uuid4()), kind=k, data=v) for k,v in signals.items()]
    body = dict(schema=1, events=events)
    batch = Batch.model_validate(body)
    assert Batch.model_validate_json(batch.model_dump_json(by_alias=True)) == batch
    registry = {"credentials": {name:digest(name) for name in
                                ("source-fulfilment", "source-reports", "operator", "admin", "approver")}}
    actor = identify("Bearer source-fulfilment", registry)
    batch.check(actor, now.timestamp())
    with pytest.raises(PermissionError):
        batch.check(identify("Bearer source-reports", registry), now.timestamp())
    with pytest.raises(ValueError):
        batch.check(actor, now.timestamp()-6)
    assert not authorize(actor, "read")
    assert not authorize(identify("Bearer operator", registry), "approve")
    assert not authorize(identify("Bearer admin", registry), "approve")
    assert not authorize(identify("Bearer approver", registry), "approve", "reports")
    assert not authorize(actor, "ingest", "fulfilment", "pilot/production")
    for bad in [dict(instance="unknown"), dict(operation="order"), dict(password="canary"),
                dict(data=dict(signals["metric"],value=float("inf"))),
                dict(data=dict(signals["metric"],unit="bytes")),dict(kind="business")]:
        with pytest.raises(ValueError) as caught:
            Batch.model_validate(dict(body, events=[events[1]|bad]))
        assert "canary" not in str(caught.value)
    with pytest.raises(ValueError):
        Batch.model_validate(dict(body, events=events*21))
