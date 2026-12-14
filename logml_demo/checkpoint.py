"""Single logical historical replay, independent of the bounded UI feed."""

from collections import Counter,defaultdict,deque
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


class Checkpoint:
    def __init__(self,root):
        self.path = Path(root)/"continuous.sqlite"

    def load(self,source):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body,digest FROM progress WHERE singleton=1").fetchone()
        if not row:
            return None
        if sha256(row[0].encode()).hexdigest()!=row[1]:
            raise ValueError("Corrupt BGL checkpoint")
        data = json.loads(row[0])
        if source["fingerprint"]!=data["fingerprint"]:
            raise ValueError("BGL checkpoint source mismatch")
        return data

    def save(self,source,uid,scorer,elapsed):
        c,o = scorer.cohort,scorer.observer
        state = dict(fingerprint=source["fingerprint"],uid=uid,elapsed=elapsed,
                     cohort=vars(c),observer={k:v for k,v in vars(o).items() if k!="events"},
                     summary=scorer.summary())
        body = json.dumps(state,default=list,separators=(",",":"),allow_nan=False)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS progress(singleton INTEGER PRIMARY KEY,body TEXT,digest TEXT)")
            db.execute("INSERT OR REPLACE INTO progress VALUES(1,?,?)",(body,sha256(body.encode()).hexdigest()))

    def reset(self):
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as db,db:
                db.execute("DELETE FROM progress WHERE singleton=1")

    @staticmethod
    def restore(data,scorer):
        if not data:
            return
        c,o = scorer.cohort,scorer.observer
        saved = data["cohort"]
        if any(saved[k]!=getattr(c,k) for k in ("threshold","start","end","percent")):
            raise ValueError("Changed replay configuration")
        vars(c).update(saved)
        c.nodes,c.selected = set(c.nodes),set(c.selected)
        c.windows = defaultdict(deque,{k:deque(v) for k,v in c.windows.items()})
        vars(o).update(data["observer"])
        o.recent = defaultdict(deque,{k:deque(v) for k,v in o.recent.items()})
        o.counts = [Counter(v) for v in o.counts]
