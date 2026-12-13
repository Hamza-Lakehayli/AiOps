"""Bounded read-only live monitor. No communication with the action controller."""

import argparse
from collections import deque
from datetime import datetime,timezone
import json
import sqlite3
import time

from lab7.selection import Notifications
from lab75 import fit,protocol
from ops7.profile import load_profile
from ops75 import forecast as early_model
from ops75.features import features
from ops75.observations import STEP,Bin
from ops751.shadow import read
from .alerts import Router
from .forecast import ShortWarnings


class Shadow:
    def __init__(self,report,bundle):
        self.router=Router()
        self.short=ShortWarnings()
        self.history=deque(maxlen=180)
        self.policy=report["policy"]["selected"]
        self.early=Notifications(self.policy)
        self.bundle=bundle

    def step(self,row,clock=time.time,*,historical=False):
        tick=row.end
        if self.history and self.history[-1].end>=tick:
            raise ValueError("Tick was already observed")
        while self.history and self.history[-1].end<tick-STEP:
            missing=Bin(self.history[-1].end+STEP)
            self.history.append(missing)
            d=self.router.step(missing)
            self.short.step(missing,d["fulfilment_delay"],missing.end+STEP)
        self.history.append(row)
        indicators=self.router.step(row)
        published=clock()
        stale=historical or not 0<=published-tick<STEP
        short=self.short.step(row,indicators["fulfilment_delay"],tick+1 if historical else published)
        if stale:
            for d in indicators.values():
                d.update(page=False,event=None,baseline_page=False,baseline_event=None)
            short.update(event=None,band=None,usable=False)
        early=None
        if tick%60==0:
            data=features(list(self.history))
            scores=early_model.score(self.bundle,[data])[0]
            delivery=clock()
            emitted=self.early.emit(tick,scores,tick+1 if historical else delivery)
            early=dict(published=delivery,warning=emitted and not stale,lead_seconds=[300,600],
                       value=scores.get(self.policy["method"]),threshold=self.policy["threshold"],
                       drift=early_model.drift(data,self.bundle["bands"]))
        return dict(tick=tick,published=published,mode="shadow",authority=False,stale=stale,
                    indicators=indicators,short=short,early=early)


def run(samples):
    if not 1<=samples<=720:
        raise ValueError("Expected 1–720 samples")
    shadow=Shadow(*fit.load(protocol.study("reliability01")))
    path=load_profile().home/"platform.sqlite"
    for i in range(samples):
        if i:
            time.sleep(max(0,shadow.history[-1].end+STEP-time.time()))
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
