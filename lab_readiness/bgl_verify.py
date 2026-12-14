"""Offline acceptance of the chronological BGL stream, separate from live AiOps."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

import psutil

from logml.windows import included,json_rows
from logml_demo.checkpoint import Checkpoint
from logml_demo.continuous import manifest,segment
from logml_demo.continuous_scoring import ContinuousScorer
from logml_demo.replay import EnvelopeValidator,iter_envelopes
from logml_demo.scenario import DEFAULT_ARTIFACTS
from logml_demo.service import RunService
from logml_demo.replay import consume_run


def digest_ids(ids):
    digest = b""
    for uid in ids:
        digest = sha256(digest+uid.encode()).digest()
    return digest.hex()


def reconcile(root,source,scorer):
    c = scorer.cohort
    start,end = source["visible_start_epoch"],source["visible_end_epoch_exclusive"]
    with closing(sqlite3.connect((root/"bgl.sqlite").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        ids = db.execute("SELECT event_id FROM events WHERE ts>=? AND ts<? ORDER BY ts,event_id",(start,end))
        if digest_ids(uid for uid, in ids)!=c.digest:
            raise ValueError("source digest mismatch")
        counts = db.execute("SELECT location,count(*) FROM events WHERE ts>=? AND ts<? GROUP BY location",(start,end))
        cohort = {node:n for node,n in counts if included(node,5)}
    if (c.total!=source["distinct_ids"] or len(c.nodes)!=source["locations"] or c.tail!=source["tail"]
            or c.watermark!=end or not c.finished or c.selected!=cohort.keys()
            or c.scored_logs!=sum(cohort.values()) or c.ticks!=(end-start+59)//60):
        raise ValueError("input totals or clock mismatch")
    decisions,days = {},set()
    count = 0
    for node,t,row in json_rows(root/"decisions.test.jsonl"):
        count += 1
        days.add((node,t//86400))
        raw = f"{t}:{row[0]}:{sum(row[1:6])}".encode()
        decisions[node] = sha256(decisions.get(node,b"")+raw).digest()
    if c.decisions!=count or c.digests!={k:v.hex() for k,v in decisions.items()}:
        raise ValueError("per-location decision mismatch")
    episodes = sum(1 for _ in json_rows(root/"episodes.test.jsonl"))
    if scorer.observer.index!=episodes or scorer.observer.metrics()["overall"].get("episodes",0)!=episodes:
        raise ValueError("observer mismatch")
    return len(days)


def direct(root,home):
    start = monotonic()
    proc = psutil.Process()
    peak = 0
    first = None
    source = manifest(root)
    store = Checkpoint(home)
    logical = uuid4().hex
    # Pause inside the burst, then discard an uncommitted suffix once.
    for cut in (150000,155000,None):
        scorer = ContinuousScorer.load(root,source)
        store.restore(store.load(source),scorer)
        c = scorer.cohort
        run = segment(root,source,200,c.last_tick,c.last_key)
        uid = uuid4().hex
        v = EnvelopeValidator(uid,None,c.start,c.end,continuous=run)
        for envelope in iter_envelopes(run["expected"](),run,uid):
            scorer.accept(v.accept(json.dumps(envelope)))
            if envelope["seq"]%1024==0:
                peak = max(peak,proc.memory_info().rss)
            if first is None and c.decisions:
                first = monotonic()-start
            if c.total==cut:
                break
        if cut!=155000:
            store.save(source,logical,scorer,monotonic()-start)
    duration = monotonic()-start
    final = ContinuousScorer.load(root,source)
    data = store.load(source)
    store.restore(data,final)
    if data["uid"]!=logical or data["summary"]!=final.summary():
        raise ValueError("checkpoint disagreement")
    days = reconcile(root,source,final)
    return dict(**final.summary(),transport="unverified",mode="direct",lag=None,location_days=days,
                seconds=round(duration,3),first_decision_s=round(first,3),peak_sampled_mib=round(peak/2**20,1),
                logs_per_s=round(c.total/duration,1))


def kafka(root,home):
    """Run real transport in three segments, forcing a non-graceful consumer loss."""
    store = Checkpoint(home)
    started = monotonic()
    first = None
    peak = lag = 0
    proc = psutil.Process()
    logical = None
    for index in range(3):
        def consume(*args,on_envelope,**kwargs):
            def interrupt(e):
                nonlocal first,peak,lag
                on_envelope(e)
                run = service._active
                if first is None and run.decisions:
                    first = monotonic()-started
                if e["seq"]%256==0:
                    peak = max(peak,proc.memory_info().rss)
                    lag = max(lag,run.logs_sent-run.logs_consumed)
                if index==0 and run.logs_consumed>=150000 and not run.stop_requested:
                    service.stop(run.run_id)
                if index==1 and e["seq"]==5000:
                    raise InterruptedError("controlled consumer interruption")
            return consume_run(*args,on_envelope=interrupt,**kwargs)
        service = RunService(artifacts=root,bootstrap="127.0.0.1:29092",consumer=consume)
        service.checkpoint = store
        service.start(mode="monitor",source="bgl-continuous",rate=500)
        run = service._active
        run.worker.join(7200)
        if run.state!=("stopped","failed","completed")[index]:
            service.shutdown()
            raise RuntimeError(run.error or run.state)
        if logical and logical!=run.run_id:
            raise ValueError("new logical run")
        logical = run.run_id
        data = store.load(service._inventory)
        if not data or data["uid"]!=logical or (index==1 and data["cohort"]["total"]<=paused):
            raise ValueError("invalid segment checkpoint")
        paused = data["cohort"]["total"]
    source = service._inventory
    scorer = ContinuousScorer.load(root,source)
    store.restore(data,scorer)
    duration = monotonic()-started
    days = reconcile(root,source,scorer)
    return dict(**scorer.summary(),transport="kafka",mode="interrupt",lag=lag,location_days=days,
                seconds=round(duration,3),first_decision_s=round(first,3),peak_sampled_mib=round(peak/2**20,1),
                logs_per_s=round(scorer.cohort.total/duration,1))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full",required=True,action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--direct",action="store_true")
    mode.add_argument("--interrupt",action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        verify = kafka if args.interrupt else direct
        print(json.dumps(verify(DEFAULT_ARTIFACTS,Path(tmp)),indent=2))
