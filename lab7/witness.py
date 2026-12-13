"""Observer-only sidecar for permitted studies with independently recorded client attempts."""

from contextlib import closing
import hmac
import json
from math import ceil
import sqlite3
import time

from . import client, stack
from ops7.profile import load_profile


def publish(cfg,merchant):
    path = cfg.home/"observer.sqlite"
    key = cfg.credential("receipt-signing")
    client.collect(merchant,cfg.credential("observer"),key,path)
    now = time.time()
    with closing(sqlite3.connect(path)) as db:
        pending = db.execute("SELECT SUM(CASE stage WHEN 'accepted' THEN 1 WHEN 'completed' THEN -1 ELSE 0 END) "
                             "FROM receipts WHERE at<=?",(now,)).fetchone()[0]
        completed = db.execute("SELECT COUNT(*) FROM receipts WHERE stage='completed' AND at>? AND at<=?",
                               (now-60,now)).fetchone()[0]
        calls = db.execute("SELECT code,duration_ms FROM attempts WHERE returned>? AND returned<=? "
                           "AND (code=201 OR code>=500)",(now-60,now)).fetchall()
    latencies = sorted(ms for code,ms in calls if code==201)
    summary = dict(at=now,pending=pending,completed=completed,available=int(len(latencies)>=50),
                   error_rate=sum(code>=500 for code,_ in calls)/len(calls) if calls else None,
                   latency_ms=latencies[ceil(.95*len(latencies))-1] if latencies else None)
    raw = json.dumps(summary,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    temp = cfg.home/"witness.new"
    temp.write_text(json.dumps(dict(summary=summary,tag=hmac.digest(key.encode(),raw,"sha256").hex())))
    temp.replace(cfg.home/"witness.json")


if __name__=="__main__":
    profile = load_profile()
    client.initialize(profile.home/"observer.sqlite")
    with stack.http(8781) as service:
        while True:
            publish(profile,service)
            time.sleep(5)
