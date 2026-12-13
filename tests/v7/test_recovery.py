import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from ops7 import api,maintenance,runtime,store,leases,incidents,audit
from ops7.profile import Profile
from lab7.client import initialize
from shop import payments, orders
from shop.common import initialize as shop_init


def setup(home):
    home.mkdir()
    (home/"registry.json").write_text('{"credentials":{}}')
    path=home/"platform.sqlite"
    cfg=Profile(home,home,"unused","observe")
    api.create_app(profile=cfg)
    runtime.initialize(path)
    shop_init(home/"orders.sqlite",orders.SCHEMA)
    shop_init(home/"payments.sqlite",payments.SCHEMA)
    initialize(home/"observer.sqlite")
    return path


def test_retention_preserves_pending_and_unprojected(tmp_path):
    home=tmp_path/"old"
    path=setup(home)
    with store.connect(path,write=True) as db:
        for n in range(3):
            db.execute("INSERT INTO outbox VALUES(?,'pilot/lab','source',?,'orders',1,'{}',?)",
                       (n+1,str(n),2 if n!=1 else None))
        db.execute("INSERT INTO projection VALUES(1,2,0)")
    assert maintenance.purge(home,100*86400)==1
    with store.connect(path) as db:
        assert {row[0] for row in db.execute("SELECT seq FROM outbox")}=={2,3}


def test_snapshot_restore_refuses_replacement_and_tamper(tmp_path):
    home=tmp_path/"old"
    setup(home)
    backup=tmp_path/"backup"
    expected=maintenance.backup(home,backup)
    target=tmp_path/"new"
    target.mkdir()
    cfg=SimpleNamespace(home=target,requested_mode="observe")
    maintenance.restore(backup,cfg,expected)
    with closing(sqlite3.connect(target/"platform.sqlite")) as db:
        assert db.execute("SELECT disabled FROM controls").fetchone()[0]==1
    with pytest.raises(ValueError):
        maintenance.restore(backup,cfg,expected)
    (backup/"orders.sqlite").write_bytes(b"corrupt")
    cfg.home=tmp_path/"other"
    cfg.home.mkdir()
    with pytest.raises(ValueError):
        maintenance.restore(backup,cfg,expected)
    assert not (cfg.home/"orders.sqlite").exists()


def test_live_backup_and_old_approval_are_refused(tmp_path):
    from ops7.policy import Qualification
    from .test_policy import example
    home=tmp_path/"test"
    path=setup(home)
    with maintenance.offline(home),pytest.raises(sqlite3.OperationalError):
        maintenance.backup(home,tmp_path/"live-copy")
    with store.connect(path,write=True) as db:
        case=incidents.reduce_incident(db,"pilot/lab","checkout",
             dict(family="fulfilment_delay",tick=90,state="confirmed",onset=30),90)
        gate=Qualification("fixture",(),False,"drain",1)
        request=leases.request(db,gate,example(),case["id"],1,"operator","key",101,True,"recommend")
        leases.approve(db,gate,example(),request["id"],"approver",102,True,"recommend")
        leases.reconcile(db,147)
        assert leases.get(db,request["id"])["reason"]=="expired"
        assert leases.claim(db,gate,example(),148,"recommend") is None
        audit.verify(db)


def test_restore_revokes_outstanding_claim_and_rotates_offsets(tmp_path):
    from ops7.policy import Qualification
    from .test_policy import example
    home=tmp_path/"old"
    path=setup(home)
    with store.connect(path,write=True) as db:
        db.execute("INSERT INTO progress VALUES(0,500)")
        case=incidents.reduce_incident(db,"pilot/lab","checkout",
             dict(family="fulfilment_delay",tick=90,state="confirmed",onset=30),90)
        gate=Qualification("fixture",(),False,"drain",1)
        req=leases.request(db,gate,example(),case["id"],1,"operator","key",101,True,"recommend")
        leases.approve(db,gate,example(),req["id"],"approver",102,True,"recommend")
        live=example(130)
        live["forecast"]=example()["forecast"]
        assert leases.claim(db,gate,live,132,"recommend")["state"]=="active"
    target=tmp_path/"new"
    target.mkdir()
    backup=tmp_path/"backup"
    maintenance.restore(backup,SimpleNamespace(home=target,requested_mode="observe"),maintenance.backup(home,backup))
    with store.connect(target/"platform.sqlite") as db:
        assert leases.get(db,req["id"])["state"]=="closed"
        assert db.execute("SELECT COUNT(*) FROM progress").fetchone()[0]==0
        audit.verify(db)
