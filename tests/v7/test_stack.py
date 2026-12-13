import json
import socket
import sqlite3
from types import SimpleNamespace

import pytest

from lab7 import client, stack


def test_busy_port_never_replaces_unrelated_service(tmp_path, monkeypatch):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        sock.listen()
        monkeypatch.setattr(stack,"PORTS",{"gateway":sock.getsockname()[1]})
        with pytest.raises(OSError):
            stack.ensure_ports_free()
        assert sock.getsockname()[1] > 0
    cfg = SimpleNamespace(home=tmp_path)
    stack.request_stop(cfg)
    assert not (tmp_path/"stop").exists()
    (tmp_path/"owner.json").write_text(json.dumps({"run":"old"}))
    stack.request_stop(cfg)
    assert (tmp_path/"stop").read_text() == "old"


def test_reconcile_refuses_unmatched_completed_job(tmp_path):
    journal = tmp_path/"observer.db"
    client.initialize(journal)
    db = sqlite3.connect(journal)
    with db:
        db.execute("INSERT INTO receipts VALUES(1,'a1','job','completed',0,'tag')")
    db.close()
    with pytest.raises(RuntimeError):
        stack.reconcile(journal,"a")
