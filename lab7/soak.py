"""Real-time acceptance harness. Never extrapolate from accelerated playback."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
import platform
import sqlite3
from contextlib import closing
from time import monotonic, sleep, time
from uuid import uuid4

import numpy as np
import psutil
import httpx

from ops7 import profile,store
from ops7.rules import FAMILIES
from . import client,evidence,other_client,stack,truth
from .evaluate import validation_inputs
from .metrics import page_metrics
from .workloads import study_path

DURATION = 2700
LOAD_START = 900


def inputs(root):
    return dict(validation=evidence.verify(root/"validation",validation_inputs(root)),
                code=evidence.code("lab7.soak","lab7.stack","lab7.client","lab7.other_client","ops7.runtime",
                                   "ops7.stream","ops7.store","ops7.investigate","shop.telemetry","shop.orders",
                                    "shop.gateway","shop.payments","shop.worker","shop.sampling","shop.common"),
                seconds=DURATION, warmup=LOAD_START, checkout_per_second=1, events_per_second=100,
                disturbances={"checkout_errors":[960,1140],"payment_latency":[1440,1620],"slow_worker":[1920,2100]})


def isolated(name):
    os.environ["OPS7_HOME"] = str(profile.ROOT/"artifacts/v7/state"/f"{name}-{uuid4().hex}")
    os.environ["OPS7_MODE"] = "observe"
    os.environ["OPS7_ADVISOR"] = "off"
    cfg = profile.load_profile()
    profile.init(cfg)
    return cfg


def traffic(api,key,second):
    batch = []
    while len(batch)<100:
        batch.extend(other_client.render(second+len(batch)))
    events = batch[:100]
    for _ in range(2):
        try:
            result = other_client.send(api,key,events)
            if result.status_code==202:
                receipt = result.json()
                return receipt["accepted"]+receipt["duplicate"]
        except httpx.HTTPError:
            continue
    return 0


def service_report(cfg, original, start, finish):
    path = cfg.home/"platform.sqlite"
    calls,jobs = truth.journal(cfg.home/"observer.sqlite")
    witness = truth.episodes(calls,jobs,int(start//5)*5,int(finish//5)*5)
    with store.connect(path) as db:
        pages = db.execute("SELECT i.family,b.published FROM inbox b JOIN incidents i ON i.id=b.incident "
                           "WHERE b.published BETWEEN ? AND ? ORDER BY b.published",(start,finish)).fetchall()
        times = [r[0] for r in db.execute("SELECT published-tick FROM decisions WHERE tick BETWEEN ? AND ?",
                                          (start+LOAD_START,finish))]
        lags = [r[0] for r in db.execute("SELECT available-received FROM projection p JOIN outbox o ON p.seq=o.seq "
                                         "WHERE o.received BETWEEN ? AND ?",(start+LOAD_START,finish))]
        signals = [json.loads(r[0]) for r in db.execute("SELECT snapshot FROM decisions WHERE tick BETWEEN ? AND ?",
                                                       (start+LOAD_START,finish))]
        observed = db.execute("""SELECT json_extract(CAST(o.payload AS TEXT),'$.data.transaction_ref'),
                                 json_extract(CAST(o.payload AS TEXT),'$.data.stage')
                                 FROM outbox o JOIN projection p ON p.seq=o.seq
                                 WHERE o.service='fulfilment' AND o.received>=?
                                 AND json_extract(CAST(o.payload AS TEXT),'$.kind')='business'""",(start,)).fetchall()
    with closing(sqlite3.connect(cfg.home/"observer.sqlite")) as observer:
        expected = observer.execute("SELECT order_id,stage FROM receipts WHERE stage IN ('accepted','completed')").fetchall()
    from collections import Counter
    actual = Counter(tuple(row) for row in observed)
    reference = Counter(expected)
    reconciliation = dict(missing=(reference-actual).total(),unexpected=(actual-reference).total(),
                          matched=(actual & reference).total(),expected=len(expected))
    results = {}
    for family in FAMILIES:
        spans = [r for r in witness["episodes"] if r["family"]==family]
        matches = page_metrics(spans,[p[1] for p in pages if p[0]==family],DURATION-LOAD_START)
        delays = matches["seconds"]
        p95 = float(np.percentile(delays,95)) if delays else None
        results[family] = dict(**matches,p95=p95,passed=p95 is not None and p95<5 and len(delays)==len(spans),
                               onset_to_page=[next((at-e["onset"] for f,at in pages if f==family and
                                   e["confirmed"]<=at<=(e["recovered"] or finish)),None) for e in spans])
    coverage = sum(all(v=="ready" for v in r["quality"].values()) for r in signals)/((DURATION-LOAD_START)//5)
    report = stack.projection(path,start,finish)
    report.update(episodes=witness["episodes"],families=results,orders=len(jobs),complete=sum(c is not None for _,c in jobs),
                  business_signals=reconciliation,
                  warnings=[r["forecast"]["published"] for r in signals if r["forecast"]
                            and r["forecast"]["tick"]==r["tick"] and r["forecast"]["warning"]],
                  attempts=len(calls),timeouts=sum(code==504 for _,code,_ in calls),
                  offered=original,unique_events=len(lags),usable_fraction=coverage,
                  decision_ms=np.percentile(times,[50,95]).tolist() if times else None,
                  projection_s=np.percentile(lags,[50,95]).tolist() if lags else None,
                  coverage_gaps=max(0,(DURATION-LOAD_START)//5-len(signals)))
    if report["decision_ms"]:
        report["decision_ms"] = [round(v*1000,3) for v in report["decision_ms"]]
    return report


def exercise(cfg):
    journal = cfg.home/"observer.sqlite"
    client.initialize(journal)
    # Windows process startup and first imports are not part of the load clock.
    shared_start = multiprocessing.get_context("spawn").Value("d",float("inf"))
    prefix = uuid4().hex
    memory = []
    outage_samples = 0
    with stack.running(cfg,soak_origin=shared_start) as cancelled, client.gateway_client() as web, \
            stack.http(8770) as api, stack.http(8781) as merchant:
        session = client.login(web,cfg.credential("customer"))
        source = cfg.credential("source-reports")
        origin = monotonic()+2
        shared_start.value = origin
        start = time()+origin-monotonic()
        proc = psutil.Process()
        orders,bursts,lags = [],[],[]
        with ThreadPoolExecutor(8) as pool:
            for second in range(DURATION):
                sleep(max(0,origin+second-monotonic()))
                if cancelled():
                    raise InterruptedError("Cancelled load")
                lags.append(monotonic()-origin-second)
                if lags[-1]>5:
                    raise RuntimeError("Host scheduling gap; refusing to replay overdue real-time offers")
                offer = client.Offer(start+second,f"{prefix}-{second}")
                orders.append(pool.submit(client.drive,web,session,journal,offer))
                if second>=LOAD_START:
                    bursts.append(pool.submit(traffic,api,source,second))
                if second%30==0:
                    memory.append(sum(p.memory_info().rss for p in [proc,*proc.children(recursive=True)]))
                    try:
                        health = api.get("/health/ready",headers=client.bearer(cfg.credential("viewer")))
                        health.raise_for_status()
                        outage_samples += int(health.json()["degraded"])
                    except httpx.HTTPError:
                        outage_samples += 1
        success = [f.result()[1] for f in orders if f.result()[0]==201]
        events = sum(f.result() for f in bursts)
        sleep(max(0,origin+DURATION+10-monotonic()))
        client.collect(merchant,cfg.credential("observer"),cfg.credential("receipt-signing"),journal)
        report = service_report(cfg,DURATION,start,start+DURATION)
        with closing(sqlite3.connect(journal)) as db:
            receipts = set(r[0] for r in db.execute("SELECT order_id FROM receipts WHERE stage='accepted'"))
        consistent = len(success)==len(set(success))==len(receipts) and set(success)==receipts
        report.update(clock="real",host=platform.processor(),started=start,elapsed_s=monotonic()-origin,
                      peak_tree_rss=max(memory),disk_bytes=sum(f.stat().st_size for f in cfg.home.glob("*") if f.is_file()),
                      offered_lag_p95_s=float(np.percentile(lags,95)),degraded_samples_30s=outage_samples,
                      report_events=events,report_rate=events/(DURATION-LOAD_START),reconciled=consistent)
        checks = report["business_signals"]
        report["integrity"] = (consistent and checks["missing"]==checks["unexpected"]==0
                               and report["accepted_events"]==report["projected"]
                               and events==(DURATION-LOAD_START)*100 and report["orders"]==report["complete"])
        report["authority"] = False
        return report


def run(root):
    os.environ["OPS7_STUDY"]=root.name
    return evidence.publish(root/"soak",inputs(root),lambda _:exercise(isolated("soak")))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    print(json.dumps(run(study_path(parser.parse_args().study))))
