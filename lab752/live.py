"""Fresh live validation on isolated shop processes, with signed receipt reconciliation."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from math import sin,pi
import multiprocessing
import sqlite3
import time
from uuid import uuid4

from lab7 import client,evidence,metrics,soak,stack,truth
from lab75 import fit
from lab751.live import DURATION,OFFER_END,rate
from ops7.rules import FAMILIES
from ops7.windows import percentile
from ops751.shadow import read
from ops752.shadow import Shadow
from . import protocol


def demand(t):
    return rate(t)*(1+.10*sin(2*pi*t/135))


def analyze(calls,jobs,timeline,start):
    end=start+DURATION
    witness=truth.episodes(calls,jobs,start,end)
    families={}
    for family in FAMILIES:
        spans=[s for s in witness["episodes"] if s["family"]==family]
        arms={}
        for arm,flag in (("v751","baseline_page"),("v752","page")):
            pages=[item["published"] for item in timeline if item["indicators"][family][flag]]
            match=metrics.page_metrics(spans,pages,DURATION)
            arms[arm]=dict(**match,emitted=len(pages),p95_s=percentile(match["seconds"]),
                           onset_delays=[next((t-s["onset"] for t in pages
                                              if s["confirmed"]<=t<=(s["recovered"] or end)),None) for s in spans])
        families[family]=arms
    return dict(start=start,end=end,episodes=witness["episodes"],families=families,
                stale=sum(item["stale"] for item in timeline),ticks=len(timeline),
                tick_to_decision_p95_s=percentile([item["published"]-item["tick"] for item in timeline]))


def reconcile(path,journal,successes):
    with closing(sqlite3.connect(journal.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        receipts=Counter(db.execute("SELECT order_id,stage FROM receipts"))
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
        observed=Counter(db.execute("""SELECT json_extract(o.payload,'$.data.transaction_ref'),
            json_extract(o.payload,'$.data.stage') FROM outbox o JOIN projection p ON p.seq=o.seq
            WHERE o.service='fulfilment' AND json_extract(o.payload,'$.kind')='business'"""))
        starts=db.execute("SELECT COUNT(*) FROM actions WHERE started IS NOT NULL").fetchone()[0]
    expected=Counter((uid,stage) for uid in successes for stage in ("accepted","completed"))
    return dict(matched=(receipts & observed).total(),missing=(receipts-observed).total(),
                unexpected=(observed-receipts).total(),starts=starts,
                reconciled=expected==receipts==observed and len(successes)==len(set(successes)))


def exercise(stage):
    monitor=Shadow(*fit.load(protocol.BASE))
    cfg=soak.isolated("adaptive")
    path=cfg.home/"platform.sqlite"
    journal=cfg.home/"observer.sqlite"
    client.initialize(journal)
    origin=multiprocessing.get_context("spawn").Value("d",float("inf"))
    prefix=uuid4().hex
    timeline,orders=[],[]
    with stack.running(cfg,soak_origin=origin) as cancelled,client.gateway_client() as web,stack.http(8781) as merchant:
        session=client.login(web,cfg.credential("customer"))
        start=(int(time.time())//5+2)*5
        anchor=time.monotonic()+start-time.time()
        origin.value=anchor-720
        next_offer=.25
        with ThreadPoolExecutor(max_workers=8) as pool:
            for elapsed in range(5,DURATION+1,5):
                while next_offer<min(elapsed,OFFER_END):
                    time.sleep(max(0,anchor+next_offer-time.monotonic()))
                    if time.monotonic()-anchor-next_offer>5:
                        raise RuntimeError("Scheduling gap; refusing catch-up burst")
                    order=client.Offer(start+next_offer,f"{prefix}-{len(orders)}")
                    orders.append(pool.submit(client.drive,web,session,journal,order))
                    next_offer+=1/demand(next_offer)
                time.sleep(max(0,anchor+elapsed-time.monotonic()))
                tick=start+elapsed
                if cancelled() or abs(time.time()-tick)>5:
                    raise RuntimeError("Invalid real-time schedule")
                timeline.append(monitor.step(read(path,tick)[0]))
        client.collect(merchant,cfg.credential("observer"),cfg.credential("receipt-signing"),journal)
        calls,jobs=truth.journal(journal)
        response=[future.result() for future in orders]
        successes=[uid for code,uid in response if code==201]
        check=reconcile(path,journal,successes)
        report=analyze(calls,jobs,timeline,start)
        completed=sum(done is not None and done<=start+DURATION for _,done in jobs)
        report.update(**check,clock="real",authority=False,offered=len(orders),attempts=len(calls),
                      accepted=len(jobs),completed=completed,elapsed_s=time.monotonic()-anchor,
                      integrity=bool(len(orders)==len(jobs)==len(successes)==completed
                                     and check["reconciled"] and not check["starts"] and not report["stale"]
                                     and report["ticks"]==DURATION//5))
        evidence.write(stage/"timeline.json",timeline)
        return report


def inputs(root):
    return dict(protocol=evidence.verify(root/"protocol",protocol.inputs()),duration=DURATION,offset_s=720,
                code=evidence.code("lab752.live","ops752.shadow","ops751.shadow","ops75.shadow","lab751.live",
                                   "lab7.soak","lab7.client","lab7.stack","lab7.metrics","ops7.stream",
                                   "shop.sampling","shop.telemetry","shop.worker","shop.orders"),authority=False)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    root=protocol.study(parser.parse_args().study)
    print(json.dumps(evidence.publish(root/"live",inputs(root),exercise)))
