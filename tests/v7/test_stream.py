from datetime import datetime, timezone
from types import SimpleNamespace
import time
import uuid

import pytest

from ops7 import store, stream
from ops7.contracts import Batch
from ops7.identity import Principal


def test_crash_redelivery_and_untrusted_input(tmp_path):
    path = tmp_path/"platform.sqlite"
    store.initialize(path)
    actor = Principal("source-orders", "producer", frozenset(["orders"]))
    batch = Batch.model_validate(dict(schema=1, events=[
        dict(id=str(uuid.uuid4()), kind="log", operation="submit", service="orders", instance="orders-a",
             at=datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),data=dict(level="info",code="started"))]))
    store.accept_batch(path, actor, batch, time.time())
    with store.connect(path) as db:
        raw = stream.envelope(db.execute("SELECT * FROM outbox").fetchone())
    def message(payload, offset):
        return SimpleNamespace(error=lambda:None, partition=lambda:1, offset=lambda:offset, value=lambda:payload)
    first = message(raw, 0)
    with pytest.raises(InterruptedError):
        stream.consume(path, SimpleNamespace(consume=lambda *a,**kw:[first],
                       commit=lambda **kw: (_ for _ in ()).throw(InterruptedError())))
    stream.project(path, [first,message(raw,1),message(raw.replace(b"started",b"failed"),2),
                          message(b"secret-canary",3)])
    with store.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM projection").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0] == 2
        assert db.execute("SELECT next_offset FROM progress").fetchone()[0] == 4
    assert b"secret-canary" not in path.read_bytes()
