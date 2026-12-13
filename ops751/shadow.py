"""Sample committed V7 telemetry without writing to the operator inbox."""

import argparse
from collections import deque
from contextlib import closing
from datetime import datetime,timezone
import json
import sqlite3
import time

from lab7.selection import Notifications
from lab75 import fit,protocol
from ops7.profile import load_profile
from ops75 import forecast
from ops75.features import features
from ops75.observations import Bin,STEP
from ops75.shadow import bins,SCOPE
from .alerts import Alerts


def read(path,tick,width=STEP):
    if not path.is_file():
        return [Bin(t) for t in range(tick-width+STEP,tick+1,STEP)]
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.5)) as db:
        db.execute("PRAGMA query_only=ON")
        rows=db.execute("""SELECT received,available,payload FROM outbox o JOIN projection p ON p.seq=o.seq
            WHERE o.scope=? AND o.service IN ('gateway','fulfilment') AND p.history_only=0
            AND received>=? AND received<=? AND available<=? ORDER BY available,o.seq""",
                        (SCOPE,tick-width-30,tick,tick))
        # Completions can be delivered by the following heartbeat. Credit them
        # only at first availability, without losing the original timestamp.
        return bins(((r,a,json.loads(raw)) for r,a,raw in rows),tick,width+30)[-width//STEP:]


class Shadow:
    def __init__(self,report,bundle):
        self.engine=Alerts(SCOPE+"/checkout")
        self.history=deque(maxlen=180)
        self.bundle=bundle
        self.policy=report["policy"]["selected"]
        self.warnings=Notifications(self.policy)
        self.previous=None

    def step(self,row,clock=time.time,*,historical=False):
        tick=row.end
        if self.previous is not None and tick<=self.previous:
            raise ValueError("Duplicate or reversed tick")
        while self.previous is not None and self.previous+STEP<tick:
            self.previous+=STEP
            missing=Bin(self.previous)
            self.history.append(missing)
            self.engine.update(missing)
        self.previous=tick
        self.history.append(row)
        indicators=self.engine.update(row)
        available=clock()
        stale=historical or not 0<=available-tick<STEP
        if stale:
            for d in indicators.values():
                d.update(page=False,event=None)
        result=dict(mode="read_only_shadow",authority=False,tick=tick,published=available,
                    stale=stale,indicators=indicators,forecast=None)
        if tick%60==0:
            data=features(list(self.history))
            scores=forecast.score(self.bundle,[data])[0]
            publication=clock()
            emitted=self.warnings.emit(tick,scores,tick+1 if historical else publication)
            result["forecast"]=dict(tick=tick,published=publication,model=self.policy["method"],
                score=scores.get(self.policy["method"]),threshold=self.policy["threshold"],
                lead_seconds=[300,600],warning=emitted and not stale and publication-tick<=10,
                reason="insufficient_evidence" if data is None else "diagnostic_only")
        return result


def run(samples):
    if not 1<=samples<=720:
        raise ValueError("Expected 1–720 samples")
    shadow=Shadow(*fit.load(protocol.study("reliability01")))
    path=load_profile().home/"platform.sqlite"
    for i in range(samples):
        if i:
            time.sleep(max(0,shadow.previous+STEP-time.time()))
        tick=int(time.time()//STEP)*STEP
        try:
            batch=read(path,tick,1800 if i==0 else STEP)
        except sqlite3.Error:
            batch=[Bin(tick)]
        for row in batch[:-1]:
            shadow.step(row,historical=True)
        result=shadow.step(batch[-1])
        result["utc"]=datetime.fromtimestamp(tick,timezone.utc).isoformat()
        print(json.dumps(result,allow_nan=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["inspect"])
    parser.add_argument("--samples",type=int,default=1)
    run(parser.parse_args().samples)
