import json
from pathlib import Path

import pytest

from ops84.policy import compile_policy
from ops92.sources import FileTail,discover


def contract():
    return compile_policy([Path("knowledge/cold-start/dispatch.md")],"company/lab/dev/dispatch")


def test_rotation_truncation_and_pending_restart(tmp_path):
    log = tmp_path/"output.log"
    log.write_bytes(b"history\n")
    def open_tail():
        return FileTail(log,contract(),"routing",tmp_path/"cursor.sqlite")
    tail = open_tail()
    assert not tail.next()
    with log.open("ab") as f:
        f.write(b"INFO customer-secret")
    assert tail.next() is None
    with log.open("ab") as f:
        f.write(b" completed\n")
    first = tail.next()
    assert first["cursor"]["offset"]==8 and "customer-secret" not in str(first)
    log.rename(tmp_path/"rotated")
    log.write_bytes(b"ERROR DB_ACQUIRE_TIMEOUT\n")
    tail = open_tail()
    assert tail.next()==first
    tail.acknowledge(first)
    second = tail.next()
    assert second["event"]["code"]=="DB_ACQUIRE_TIMEOUT"
    tail.acknowledge(second)
    log.write_bytes(b"INFO more-private-data and a longer line\n")
    third = tail.next()
    assert [r["cursor"]["generation"] for r in (first,second,third)]==[0,1,2]
    assert len({r["event"]["id"] for r in (first,second,third)})==3
    with pytest.raises(ValueError):
        tail.acknowledge(second)
    tail.acknowledge(third)
    assert not open_tail().next()
    assert b"customer-secret" not in tail.db.read_bytes()


def test_metadata_matches_cannot_enrol_or_leak(tmp_path):
    spec = tmp_path/"compose.yml"
    spec.write_text("services:\n  routing:\n    image: local:v3\n    environment: [PRIVATE=secret]\n")
    policy = contract()
    exporter = dict(namespace=policy["namespace"],service="routing",version="v3",read_only=True)
    items = discover(policy,processes=["routing.exe","routing","private"],compose=spec,
                     exporters=[exporter,dict(exporter,namespace="other")])
    assert [r["status"] for r in items]==["ambiguous","version_match","version_match"]
    assert not any(r["authority"] for r in items)
    assert "private" not in json.dumps(items).lower() and "secret" not in str(items)
