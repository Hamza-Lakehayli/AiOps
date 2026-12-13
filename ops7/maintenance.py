"""Offline local maintenance for bounded data and verified, fail-closed recovery."""

from contextlib import closing,contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time

from . import audit,leases,store

TABLES = {
    "platform.sqlite":("outbox","projection","incidents","inbox","actions","control_log"),
    "orders.sqlite":("orders","jobs","receipts"),
    "payments.sqlite":("authorizations",),
    "observer.sqlite":("attempts","receipts","status_reads"),
}
DAY = 86400


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def counts(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Database integrity check failed")
        return {table:db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES[path.name]}


@contextmanager
def offline(home):
    with closing(sqlite3.connect(home/"supervisor.sqlite",timeout=.1)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        if (home/"owner.json").exists():
            raise RuntimeError("Live or unreconciled supervisor")
        yield


def copy_database(src,dst):
    if src.is_symlink() or not src.is_file() or dst.exists():
        raise ValueError("Expected an ordinary source and a new database")
    with closing(sqlite3.connect(src.resolve().as_uri()+"?mode=ro",uri=True)) as original, \
            closing(sqlite3.connect(dst)) as target:
        original.backup(target,pages=256)
    return counts(dst)


def backup(home,dest):
    if dest.exists():
        raise FileExistsError(dest)
    with offline(home), TemporaryDirectory(dir=dest.parent) as temp:
        stage = Path(temp)/"backup"
        stage.mkdir()
        with store.connect(home/"platform.sqlite") as db:
            head = audit.verify(db)
        manifest = dict(version=1,head=head,files={})
        for name in TABLES:
            path = stage/name
            sizes = copy_database(home/name,path)
            manifest["files"][name] = dict(counts=sizes,sha256=file_hash(path))
        (stage/"backup.json").write_bytes(store.encode(manifest))
        stage.rename(dest)
    return file_hash(dest/"backup.json")


def restore(source,cfg,expected):
    """Never replace an existing state directory or copy credentials from the backup."""
    if cfg.requested_mode!="observe" or file_hash(source/"backup.json")!=expected:
        raise ValueError("Invalid recovery profile or manifest")
    manifest = json.loads((source/"backup.json").read_bytes())
    if set(manifest["files"])!=set(TABLES) or manifest["version"]!=1:
        raise ValueError("Incomplete database inventory")
    with offline(cfg.home), TemporaryDirectory(dir=cfg.home) as temp:
        stage = Path(temp)
        if any(p.name not in ("registry.json","supervisor.sqlite","supervisor.sqlite-journal",stage.name)
               for p in cfg.home.iterdir()):
            raise ValueError("Restore requires a new profile")
        for name,meta in manifest["files"].items():
            if file_hash(source/name)!=meta["sha256"]:
                raise ValueError("Backup payload mismatch")
            if copy_database(source/name,stage/name)!=meta["counts"]:
                raise ValueError("Row counts changed")
        with store.connect(stage/"platform.sqlite",write=True) as db:
            if audit.verify(db)!=manifest["head"]:
                raise ValueError("Stale action chain")
            now = time.time()
            leases.reconcile(db,now,restart=True)
            leases.disable(db,"restore",now)
            db.execute("DELETE FROM components")
            db.execute("DELETE FROM verification")
            db.execute("DELETE FROM command_receipts")
            db.execute("DELETE FROM runtime_state")
            # New profile means a new broker namespace and new offsets.
            db.execute("DELETE FROM progress")
            db.execute("UPDATE outbox SET delivered=NULL WHERE seq NOT IN (SELECT seq FROM projection)")
            audit.verify(db)
        with store.connect(stage/"orders.sqlite",write=True) as db:
            db.execute("UPDATE jobs SET epoch=epoch+1,owner=NULL,expires=NULL WHERE finished=0")
        for name in TABLES:
            (stage/name).rename(cfg.home/name)
    return {name:counts(cfg.home/name) for name in TABLES}


def purge(home,now):
    """Keep outstanding delivery and preserve evidence beneath every open incident."""
    with offline(home), store.connect(home/"platform.sqlite",write=True) as db:
        audit.verify(db)
        first = db.execute("SELECT MIN(opened) FROM incidents WHERE state!='resolved'").fetchone()[0]
        keep_from = (first-900) if first is not None else now
        raw = min(keep_from,now-7*DAY)
        db.execute("CREATE TEMP TABLE expired AS SELECT o.seq FROM outbox o JOIN projection p ON o.seq=p.seq "
                   "WHERE o.received<? AND o.delivered IS NOT NULL",(raw,))
        db.execute("DELETE FROM projection WHERE seq IN (SELECT seq FROM expired)")
        deleted = db.execute("DELETE FROM outbox WHERE seq IN (SELECT seq FROM expired)").rowcount
        db.execute("DELETE FROM quarantine WHERE at<?",(raw,))
        db.execute("DELETE FROM decisions WHERE published<?",(min(keep_from,now-30*DAY),))
        db.execute("DELETE FROM admissions WHERE at<?",(now-1,))
        db.execute("CREATE TEMP TABLE closed AS SELECT id FROM incidents WHERE state='resolved' AND updated<? "
                   "AND id NOT IN (SELECT incident FROM actions WHERE state!='closed')",(now-90*DAY,))
        for table in ("incident_history","inbox"):
            db.execute(f"DELETE FROM {table} WHERE incident IN (SELECT id FROM closed)")
        db.execute("DELETE FROM incidents WHERE id IN (SELECT id FROM closed)")
        # Checkpoint a fully expired chain as one unit; never remove the middle of the hash chain.
        records = db.execute("SELECT payload FROM control_log ORDER BY seq").fetchall()
        if (records and all(json.loads(r[0])["at"]<now-90*DAY for r in records)
                and not db.execute("SELECT 1 FROM actions WHERE state!='closed'").fetchone()):
            head = audit.verify(db)
            for table in ("verification","actions","command_receipts","control_log"):
                db.execute(f"DELETE FROM {table}")
            audit.append(db,now,"retention","checkpoint",reason=head)
        audit.verify(db)
        return deleted
