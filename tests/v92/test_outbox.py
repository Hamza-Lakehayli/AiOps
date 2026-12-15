from pathlib import Path
import sqlite3

import pytest

from ops84.policy import compile_policy
from ops92.envelope import prepare
from ops92.outbox import Full,Outbox
from ops92.sources import FileTail


def pending(tmp_path):
    policy = compile_policy([Path("knowledge/cold-start/dispatch.md")],"company/lab/dev/dispatch")
    path = tmp_path/"events.log"
    path.touch()
    tail = FileTail(path,policy,"routing",tmp_path/"cursor.sqlite",clock=lambda:1000)
    path.write_bytes(b"INFO customer-secret completed\n")
    item = tail.next()
    return prepare(policy,item["event"],None,None,1000),item["cursor"]


def test_restart_before_ack_and_delivery_after_reopen(tmp_path):
    path = tmp_path/"db"
    data,cursor = pending(tmp_path)
    box = Outbox(path,clock=lambda:1000)
    assert box.enqueue("app",data,cursor)=="queued"
    restored = Outbox(path,clock=lambda:1001)
    assert restored.owner==box.owner
    assert restored.enqueue("app",dict(data,received_at=1001),cursor)=="duplicate"
    row, = restored.rows()
    assert row["state"]=="queued" and row["received"]==1000
    restored.delivered([row["seq"]])
    assert box.status()["states"]=={"delivered":1}
    with pytest.raises(ValueError,match="id_conflict"):
        box.enqueue("app",dict(data,digest="changed"),cursor)
    with box.db() as db:
        assert db.execute("SELECT position FROM file_offsets").fetchone()[0]==cursor["end"]
    assert b"customer-secret" not in path.read_bytes()


def test_spool_refuses_full_and_rolls_back_cursor_fault(tmp_path):
    data,cursor = pending(tmp_path)
    box = Outbox(tmp_path/"db",max_bytes=1,clock=lambda:1000)
    with pytest.raises(Full):
        box.enqueue("app",data,cursor)
    box.max_bytes=4096
    with box.db(True) as db:
        db.execute("CREATE TRIGGER full BEFORE INSERT ON file_offsets BEGIN SELECT RAISE(ABORT,'disk full'); END")
    with pytest.raises(sqlite3.IntegrityError,match="disk full"):
        box.enqueue("app",data,cursor)
    assert not box.rows()
    with box.db() as db:
        assert not db.execute("SELECT * FROM file_offsets").fetchall()


def test_retention_reports_gaps(tmp_path):
    data,_ = pending(tmp_path)
    box = Outbox(tmp_path/"db",clock=lambda:1000,retention=60)
    box.enqueue("app",data)
    with box.db(True) as db:
        box.expire(db,1061)
    assert box.status()["expired"]==1 and not box.rows()
