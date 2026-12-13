"""Wall-clock read-only validation against local services and an independent client."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import multiprocessing
import re
import sqlite3
import time
from uuid import uuid4

from lab7 import client,evidence,metrics,selection,soak,stack,truth
from lab75 import fit,protocol
from ops7.profile import ROOT
from ops7.rules import FAMILIES
from ops7.windows import percentile
from ops751.shadow import Shadow,read

DURATION=36*60
OFFER_END=29*60
BASE=protocol.study("reliability01")


def study(name):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,39}",name):
        raise ValueError("Invalid study")
    return ROOT/"artifacts/v751"/name


def rate(second):
    if second<900 or second>=1440:
        return 1
    return 1+2*min(1,(second-900)/360)


def outcome(calls,jobs,log,start,end):
    reference=truth.episodes(calls,jobs,start,end)
    families={}
    for family in FAMILIES:
        spans=[e for e in reference["episodes"] if e["family"]==family]
        pages=[r["published"] for r in log if r["indicators"][family]["page"]]
        matched=metrics.page_metrics(spans,pages,end-start)
        families[family]=dict(**matched,p95_s=percentile(matched["seconds"]),emitted=len(pages),
             onset_to_page_s=[next((t-e["onset"] for t in pages if e["confirmed"]<=t<=(e["recovered"] or end)),None)
                              for e in spans])
    forecasts=[r["forecast"] for r in log if r["forecast"]]
    alerts=[r["published"] for r in forecasts if r["warning"]]
    counts,leads=selection.match(alerts,[e for e in reference["episodes"] if e["family"]=="fulfilment_delay"],end)
    return dict(families=families,episodes=reference["episodes"],
                forecast=dict(scored=sum(r["score"] is not None for r in forecasts),emissions=len(alerts),
                              counts=counts,lead_s=leads),
                ticks=len(log),stale=sum(r["stale"] for r in log),
                tick_to_publication_p95_s=percentile([r["published"]-r["tick"] for r in log]))


def exercise(stage):
    shadow=Shadow(*fit.load(BASE))
    cfg=soak.isolated("quality")
    journal=cfg.home/"observer.sqlite"
    client.initialize(journal)
    origin=multiprocessing.get_context("spawn").Value("d",float("inf"))
    prefix=uuid4().hex
    events=[]
    futures=[]
    path=cfg.home/"platform.sqlite"
    with stack.running(cfg,soak_origin=origin) as cancelled,client.gateway_client() as web,stack.http(8781) as orders:
        session=client.login(web,cfg.credential("customer"))
        start=(int(time.time())//5+2)*5
        anchor=time.monotonic()+start-time.time()
        origin.value=anchor-720
        next_offer=.25
        with ThreadPoolExecutor(max_workers=8) as pool:
            for t in range(0,DURATION+1,5):
                while next_offer<min(t,OFFER_END):
                    time.sleep(max(0,anchor+next_offer-time.monotonic()))
                    if time.monotonic()-anchor-next_offer>5:
                        raise RuntimeError("Scheduling interruption: no catch-up burst allowed")
                    offer=client.Offer(start+next_offer,f"{prefix}-{len(futures)}")
                    futures.append(pool.submit(client.drive,web,session,journal,offer))
                    next_offer+=1/rate(next_offer)
                time.sleep(max(0,anchor+t-time.monotonic()))
                if cancelled() or abs(time.time()-start-t)>5:
                    raise RuntimeError("Interrupted wall-clock trial")
                if t:
                    events.append(shadow.step(read(path,start+t)[0]))
        responses=[f.result() for f in futures]
        client.collect(orders,cfg.credential("observer"),cfg.credential("receipt-signing"),journal)
        calls,jobs=truth.journal(journal)
        report=outcome(calls,jobs,events,start,start+DURATION)
        with closing(sqlite3.connect(journal)) as db:
            expected=Counter(db.execute("SELECT order_id,stage FROM receipts"))
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            observed=Counter(db.execute("""SELECT json_extract(o.payload,'$.data.transaction_ref'),
                json_extract(o.payload,'$.data.stage') FROM outbox o JOIN projection p ON p.seq=o.seq
                WHERE o.service='fulfilment' AND json_extract(o.payload,'$.kind')='business'"""))
            starts=db.execute("SELECT COUNT(*) FROM actions WHERE started IS NOT NULL").fetchone()[0]
        successes=[uid for code,uid in responses if code==201]
        completed=sum(done is not None for _,done in jobs)
        report.update(clock="real",authority=False,offered=len(futures),attempts=len(calls),accepted=len(jobs),
            completed=completed,signals=sum(expected.values()),missing=(expected-observed).total(),
            unexpected=(observed-expected).total(),starts=starts,elapsed_s=time.monotonic()-anchor,
            integrity=bool(len(successes)==len(futures)==len(set(successes))==len(jobs)==completed
                           and expected==observed and all(expected[uid,"completed"]==1 for uid in successes)
                           and not starts and len(events)==DURATION//5 and not report["stale"]))
        evidence.write(stage/"timeline.json",events)
        return report


def inputs():
    return dict(fit=evidence.verify(BASE/"fit",fit.inputs(BASE)),duration=DURATION,offer_end=OFFER_END,
        code=evidence.code("lab751.live","ops751.alerts","ops751.shadow","ops75.shadow","lab7.soak",
                           "lab7.stack","lab7.client","lab7.truth","lab7.metrics","shop.sampling",
                           "shop.telemetry","ops7.stream","ops7.rules","ops7.runtime"),
        authority=False,offset_s=720)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    root=study(parser.parse_args().study)
    print(json.dumps(evidence.publish(root/"live",inputs(),exercise)))
