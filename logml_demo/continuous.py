"""Read-only chronological test source. No labels, training rows or clip overrides."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import time

from .scenario import DEFAULT_ARTIFACTS, _utc

FIELDS = ("event_id","ts","location","level","component","message")


class Pacer:
    """Monotonic pacing with at most 20 ms of scheduler catch-up credit."""
    def __init__(self,rate,clock=time.monotonic):
        if rate not in (50,200,500):
            raise ValueError("Unsupported replay rate")
        self.clock,self.rate = clock,rate
        self.due = None
        self.previous = None
        self.consumed = -1
        self.peak_lag = 0

    def wait(self,envelope,stop,poll):
        while envelope["seq"]-self.consumed>2048:
            if stop.is_set():
                return False
            poll(.01)
        self.peak_lag = max(self.peak_lag,envelope["seq"]-self.consumed)
        if envelope["kind"]=="log":
            now = self.clock()
            if self.previous is None:
                self.due = now
            else:
                # Event.wait(0.002) can take 15 ms on Windows. Carry that
                # oversleep to the next deadline, not to all subsequent logs.
                step = max(1/self.rate,min(2,(envelope["ts"]-self.previous)/3600))
                self.due = max(self.due+step,now-.020)
            self.previous = envelope["ts"]
            if self.due>now and stop.wait(self.due-now):
                return False
        return not stop.is_set()


def segment(root,source,rate=200,last_tick=None,last_key=None):
    """Private run data, never populated by the client."""
    return dict(source,pacer=Pacer(rate),last_tick=last_tick,last_key=last_key,
                expected=lambda:iter_range(root,after=last_key))


def _bounds(root):
    split = json.loads((root/"splits.json").read_text(encoding="utf8"))
    start,end = split["bounds"]["test"]
    if type(start)!=int or type(end)!=int or start%60 or end<=start or split["cohort_percent"]!=5:
        raise ValueError("Invalid BGL test split")
    return start,end


def _open(root):
    path = root/"bgl.sqlite"
    if not path.is_file():
        raise FileNotFoundError("Base BGL absente")
    return sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)


def iter_range(artifacts=DEFAULT_ARTIFACTS, *, after=None):
    root = Path(artifacts).resolve()
    start,end = _bounds(root)
    query = """SELECT event_id,ts,location,level,component,message FROM events
               WHERE ts>=? AND ts<?"""
    params = [start,end]
    if after is not None:
        query += " AND (ts,event_id)>(?,?)"
        params.extend(after)
    with closing(_open(root)) as db:
        cursor = db.execute(query+" ORDER BY ts,event_id",params)
        previous = after
        while batch:=cursor.fetchmany(1024):
            for row in batch:
                key = row[1],row[0]
                if previous is not None and key<=tuple(previous):
                    raise ValueError("Duplicate BGL key")
                previous = key
                event = dict(zip(FIELDS,row,strict=True))
                event["message"] = event["message"] or ""
                yield event


def manifest(artifacts=DEFAULT_ARTIFACTS, *, checkpoint=None):
    root = Path(artifacts).resolve()
    start,end = _bounds(root)
    with closing(_open(root)) as db:
        count,distinct,locations,tail = db.execute(
            """SELECT count(*),count(DISTINCT event_id),count(DISTINCT location),sum(ts>=?)
               FROM events WHERE ts>=? AND ts<?""",(end-end%60,start,end)).fetchone()
    if count!=distinct or not count:
        raise ValueError("Duplicate or missing BGL event IDs")
    digest = sha256(f"bgl-continuous:1:{start}:{end}:5:1800:600:60".encode())
    for row in iter_range(root):
        digest.update(json.dumps(list(row.values()),separators=(",",":")).encode()+b"\n")
    if checkpoint is not None and checkpoint["fingerprint"]!=digest.hexdigest():
        raise ValueError("BGL checkpoint source mismatch")
    return dict(continuous=True,selection="bgl-continuous",location=None,
                visible_start_epoch=start,warmup_start_epoch=start,visible_end_epoch_exclusive=end,
                visible_start_utc=_utc(start),visible_end_utc=_utc(end),logs_total=count,
                distinct_ids=distinct,locations=locations,tail=tail,fingerprint=digest.hexdigest())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory",action="store_true",required=True)
    parser.parse_args()
    print(json.dumps(manifest(),indent=2))
