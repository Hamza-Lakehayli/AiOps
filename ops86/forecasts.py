"""Bounded local lifecycle of live projections, separate from incident confirmation."""

from collections import deque
from contextlib import closing
import json
import sqlite3
from uuid import uuid4

from .agent import covered, projection
from .operations import expire, proposal
from .predictions import breached, outlook

LIMIT = 200


class Forecasts:
    def __init__(self, path, now):
        self.path = path
        self.active = {}
        self.outlooks = []
        self.history = deque(maxlen=LIMIT)
        self.settling = {}
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS forecasts(id TEXT PRIMARY KEY, app TEXT, ended REAL, body TEXT)")
            rows = db.execute("SELECT body FROM forecasts ORDER BY ended IS NULL,ended,rowid").fetchall()
        changed = []
        for raw, in rows:
            item = json.loads(raw)
            if not item.get("outcome"):
                self.finish(item,now,"restart",None)
                changed.append(item)
            else:
                self.history.appendleft(item)
        self.save(changed)

    def save(self, items):
        if not items:
            return
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executemany("INSERT OR REPLACE INTO forecasts VALUES(?,?,?,?)",
                           [(f["id"],f["app"],f.get("ended"),json.dumps(f,allow_nan=False)) for f in items])
            db.execute("DELETE FROM forecasts WHERE ended IS NOT NULL AND id NOT IN "
                       "(SELECT id FROM forecasts WHERE ended IS NOT NULL ORDER BY ended DESC,rowid DESC LIMIT ?)",(LIMIT,))

    def remove(self, app):
        self.outlooks = [r for r in self.outlooks if r["app"]!=app]
        self.active = {k:f for k,f in self.active.items() if f["app"] != app}
        self.settling = {k:f for k,f in self.settling.items() if f["app"] != app}
        self.history = deque((f for f in self.history if f["app"] != app),maxlen=LIMIT)

    def finish(self, item, now, outcome, final):
        item.update(ended=now,outcome=outcome,final=final)
        expire(item,now)
        self.history.appendleft(item)
        if len(self.history)==LIMIT:
            retained = {f["id"] for f in self.history}
            self.settling = {k:f for k,f in self.settling.items() if f["id"] in retained}

    def update(self, streams, now):
        changes = []
        current = []
        for stream in streams:
            app,service,points,field,limit,comparator = (*stream,">=") if len(stream)==5 else stream
            key = app,service,field,limit,comparator
            raw = [(p["at"],p[field]) for p in points if now-60<=p["at"]<=now and p.get(field) is not None]
            values = sorted(dict(raw).items())
            risk = projection(values,field,limit,now)
            if risk and any(t==risk["at"] and breached(v,limit,comparator) for t,v in raw):
                risk = None
            current.append(outlook(app,service,field,limit,values,now,risk,comparator))
            # A single dip ends the projection, but only fresh, sustained
            # observations can later confirm that this metric settled.
            settling = self.settling.get(key)
            if settling:
                recent = [(t,v) for t,v in values if t >= settling["final_at"]]
                if (risk or not covered(values,now) or now-settling["ended"]>30 or
                        any(breached(v,limit,comparator) for t,v in raw if t>=settling["final_at"])):
                    del self.settling[key]
                elif len({t for t,v in recent}) >= 3 and recent[-1][1] < settling["value"]:
                    settling.update(stable_at=recent[-1][0],stable_value=recent[-1][1])
                    changes.append(settling)
                    del self.settling[key]
            old = self.active.get(key)
            if old:
                # A breach between collection cycles still ends the episode.
                crossed = next((v for t,v in raw if t>=old["at"] and breached(v,limit,comparator)),None)
                if crossed is not None or not risk:
                    if crossed is not None:
                        outcome, final = "crossed", crossed
                    elif not covered(values,now):
                        outcome, final = "gap", None
                    else:
                        final = values[-1][1]
                        outcome = "eased" if final < old["value"] else "withdrawn"
                        if outcome == "eased":
                            old["final_at"] = values[-1][0]
                            self.settling[key] = old
                    self.finish(old,now,outcome,final)
                    changes.append(old)
                    del self.active[key]
                    old = None
            if not risk:
                continue
            if old is None:
                old = dict(id=uuid4().hex,app=app,service=service,started=now,initial=risk["value"],
                           initial_band=risk["band"],initial_eta=risk["eta_s"],comparator=comparator, **risk)
                self.active[key] = old
            elif all(old[k]==v for k,v in risk.items()):
                continue
            else:
                if not 0<=risk["at"]-old["at"]<=10:
                    old.pop("imminent_since",None)
                    expire(old,now)
                old.update(risk)
            old["published"] = now
            if risk["band"] == "imminent":
                old.setdefault("imminent_since",risk["at"])
                if risk["at"]-old["imminent_since"] >= 10 and "proposal" not in old:
                    old["proposal"] = proposal(field,now,"Vérifier la tendance et le seuil sur de nouvelles mesures.")
            else:
                old.pop("imminent_since",None)
                expire(old,now)
            changes.append(old)
        self.outlooks = current
        self.save(changes)
