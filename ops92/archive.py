"""Independent, bounded local copy of byte-matched records, not a live input."""

from contextlib import closing
import json
import sqlite3
import time

from ops84.extract import fingerprint


class Archive:
    def __init__(self,path,clock=time.time,retention=86400,max_rows=50000):
        self.path,self.clock = path,clock
        self.retention,self.max_rows = retention,max_rows
        with closing(sqlite3.connect(path)) as db,db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS events(
                  seq INTEGER PRIMARY KEY,uid TEXT UNIQUE,contract TEXT,available REAL,body BLOB);
                CREATE TABLE IF NOT EXISTS losses(
                  contract TEXT PRIMARY KEY,first REAL,last REAL,n INTEGER);
                CREATE INDEX IF NOT EXISTS archived_by_time ON events(available);
            """)

    def append(self,row):
        now = self.clock()
        data = json.loads(row["payload"])
        if (data["source_id"]!=row["uid"] or data["digest"]!=row["digest"]
                or data["at"]>data["received_at"] or data["received_at"]>now):
            raise ValueError("Invalid archive source")
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT body FROM events WHERE uid=?",(row["uid"],)).fetchone()
            if old:
                if old[0]!=row["payload"]:
                    raise ValueError("Archive conflict")
                return False
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)",
                       (row["seq"],row["uid"],data["contract"],now,row["payload"]))
            self._expire(db,now)
            return True

    def _expire(self,db,now):
        cutoff = now-self.retention
        limit = db.execute("SELECT seq FROM events ORDER BY seq DESC LIMIT 1 OFFSET ?",(self.max_rows,)).fetchone()
        boundary = limit[0] if limit else -1
        if not limit and not db.execute("SELECT 1 FROM events WHERE available<? LIMIT 1",(cutoff,)).fetchone():
            return
        params = cutoff,boundary
        db.execute("""INSERT INTO losses SELECT contract,min(available),max(available),count(*)
                      FROM events WHERE available<? OR seq<=? GROUP BY contract
                      ON CONFLICT(contract) DO UPDATE SET last=excluded.last,n=n+excluded.n""",params)
        db.execute("DELETE FROM events WHERE available<? OR seq<=?",params)

    def read(self,policy,until=None):
        contract = fingerprint(policy)
        now = self.clock()
        if until is None:
            until = now
        if until>now:
            raise ValueError("Future watermark")
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            self._expire(db,now)
            gaps = db.execute("SELECT n FROM losses WHERE contract=? AND first<=?",(contract,until)).fetchone()
            records = [dict(seq=seq,available=at,data=json.loads(body)) for seq,at,body in db.execute(
                "SELECT seq,available,body FROM events WHERE contract=? AND available<=? ORDER BY seq",(contract,until))]
        return dict(records=records,gaps=gaps[0] if gaps else 0)
