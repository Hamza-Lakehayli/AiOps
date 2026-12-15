"""Write-ahead masked receipts. Only committed rows may be acknowledged."""

from contextlib import closing,contextmanager
import json
import re
import sqlite3
import time
from uuid import uuid4

from ops84.extract import fingerprint
from ops85.patterns import template


class Full(Exception):
    pass


def encode(data):
    return json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def validate_cursor(data,cursor):
    if (not isinstance(cursor,dict) or set(cursor)!={"source","generation","offset","end"}
            or not isinstance(cursor["source"],str) or not re.fullmatch("[0-9a-f]{64}",cursor["source"])
            or any(type(cursor[k])!=int or not 0<=cursor[k]<2**63 for k in ("generation","offset","end"))
            or not 0<cursor["end"]-cursor["offset"]<=4096):
        raise ValueError("cursor")
    uid = fingerprint([cursor["source"],cursor["generation"],cursor["offset"]])
    if fingerprint([data["contract"],data["service"],uid])!=data["source_id"]:
        raise ValueError("cursor")


class Outbox:
    def __init__(self,path,*,clock=time.time,max_bytes=32*1024*1024,retention=86400):
        self.path,self.clock = path,clock
        self.max_bytes,self.retention = max_bytes,retention
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS transport(id INTEGER PRIMARY KEY,owner TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS spool(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,app TEXT NOT NULL,uid TEXT UNIQUE NOT NULL,
                    digest TEXT NOT NULL,received REAL NOT NULL,payload BLOB NOT NULL,
                    state TEXT NOT NULL,delivered REAL,processed REAL,result TEXT);
                CREATE INDEX IF NOT EXISTS spool_state ON spool(state,seq);
                CREATE INDEX IF NOT EXISTS spool_time ON spool(received);
                CREATE INDEX IF NOT EXISTS pending_apps ON spool(app) WHERE processed IS NULL;
                CREATE TABLE IF NOT EXISTS spool_size(id INTEGER PRIMARY KEY,bytes INTEGER);
                INSERT OR IGNORE INTO spool_size SELECT 1,coalesce(sum(length(payload)),0) FROM spool;
                CREATE TRIGGER IF NOT EXISTS size_on_insert AFTER INSERT ON spool
                  BEGIN UPDATE spool_size SET bytes=bytes+length(NEW.payload) WHERE id=1; END;
                CREATE TRIGGER IF NOT EXISTS size_on_delete AFTER DELETE ON spool
                  BEGIN UPDATE spool_size SET bytes=bytes-length(OLD.payload) WHERE id=1; END;
                CREATE TABLE IF NOT EXISTS file_offsets(
                    source TEXT PRIMARY KEY,generation INTEGER NOT NULL,position INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS gaps(first REAL,last REAL,records INTEGER,dropped INTEGER);
            """)
            db.execute("INSERT OR IGNORE INTO transport VALUES(1,?)",(uuid4().hex,))
            self.owner = db.execute("SELECT owner FROM transport WHERE id=1").fetchone()[0]

    @contextmanager
    def db(self,write=False):
        with closing(sqlite3.connect(self.path,timeout=3)) as db,db:
            db.row_factory = sqlite3.Row
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def enqueue(self,app,data,cursor=None):
        if "message" in data or data.get("shape")!=template(data.get("shape") or ""):
            raise ValueError("unmasked")
        if cursor is not None:
            validate_cursor(data,cursor)
        payload = encode(data)
        with self.db(True) as db:
            now = self.clock()
            self.expire(db,now)
            old = db.execute("SELECT digest,state FROM spool WHERE uid=?",(data["source_id"],)).fetchone()
            if old:
                if old["digest"]!=data["digest"]:
                    raise ValueError("id_conflict")
                return "duplicate"
            used = db.execute("SELECT bytes FROM spool_size WHERE id=1").fetchone()[0]
            if used+len(payload)>self.max_bytes:
                raise Full("spool_full")
            db.execute("INSERT INTO spool(app,uid,digest,received,payload,state) VALUES(?,?,?,?,?,'queued')",
                       (app,data["source_id"],data["digest"],data["received_at"],payload))
            if cursor is not None:
                old = db.execute("SELECT generation,position FROM file_offsets WHERE source=?",
                                 (cursor["source"],)).fetchone()
                if old and (cursor["generation"],cursor["offset"])<tuple(old):
                    raise ValueError("cursor_reversal")
                db.execute("INSERT OR REPLACE INTO file_offsets VALUES(?,?,?)",
                           (cursor["source"],cursor["generation"],cursor["end"]))
        return "queued"

    def expire(self,db,now):
        cutoff = now-self.retention
        first,last,n,lost = db.execute("SELECT min(received),max(received),count(*),sum(processed IS NULL) "
                                       "FROM spool WHERE received<?",(cutoff,)).fetchone()
        if n:
            db.execute("""INSERT INTO gaps(rowid,first,last,records,dropped) VALUES(1,?,?,?,?)
                          ON CONFLICT(rowid) DO UPDATE SET last=excluded.last,
                          records=records+excluded.records,dropped=dropped+excluded.dropped""",(first,last,n,lost))
            db.execute("DELETE FROM spool WHERE received<?",(cutoff,))

    def rows(self,where="1",params=(),limit=128):
        with self.db() as db:
            return db.execute(f"SELECT * FROM spool WHERE {where} ORDER BY seq LIMIT ?",(*params,limit)).fetchall()

    def status(self):
        with self.db() as db:
            states = dict(db.execute("SELECT state,count(*) FROM spool GROUP BY state"))
            n,at = db.execute("SELECT count(*),min(received) FROM spool WHERE processed IS NULL").fetchone()
            expired,dropped = db.execute("SELECT coalesce(sum(records),0),coalesce(sum(dropped),0) FROM gaps").fetchone()
            return dict(states=states,pending=n,oldest_s=max(0,self.clock()-at) if at is not None else 0,
                        expired=expired,dropped=dropped)

    def delivered(self,seqs):
        with self.db(True) as db:
            db.executemany("UPDATE spool SET delivered=?,state='delivered' WHERE seq=? AND state='queued'",
                           [(self.clock(),seq) for seq in seqs])

    def finish(self,db,seq,result,quarantine=False):
        db.execute("""UPDATE spool SET processed=?,state=?,result=?
                      WHERE seq=? AND processed IS NULL""",
                   (self.clock(),"quarantined" if quarantine else "processed",result,seq))
