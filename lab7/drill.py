"""Use an isolated Kafka topic and owned shop children for the recovery drill."""

import argparse
from contextlib import closing,contextmanager
import json
import multiprocessing
import sqlite3
import time
from uuid import uuid4

from ops7 import audit,maintenance,store,stream
from . import client,evidence,other_client,soak,stack
from .workloads import study_path


@contextmanager
def services(cfg):
    stack.ensure_ports_free()
    ctx=multiprocessing.get_context("spawn")
    stop=ctx.Event()
    children=[]
    try:
        for name in ("platform","payments","orders","gateway","primary","runtime"):
            child=ctx.Process(target=stack.serve,args=(name,cfg,stop,None),daemon=True)
            child.start()
            children.append(child)
            if name in stack.PORTS:
                stack.wait_ready(cfg,children,name)
        yield children
    finally:
        stop.set()
        for child in children:
            child.join(10)
            if child.is_alive():
                child.terminate()
                child.join(2)


def replay_after_crash(path,producer,consumer,topic,bootstrap):
    """Leave one database commit without an offset commit, then join with a fresh consumer."""
    stream.relay(path,producer,topic)
    first=consumer.consume(500,timeout=5)
    if not first:
        raise TimeoutError("No Kafka records during fault drill")
    stream.project(path,first)
    offsets={(m.partition(),m.offset()) for m in first}
    consumer.close()
    sender,restarted=stream.clients(bootstrap,topic,topic)
    try:
        again=restarted.consume(500,timeout=5)
        if not offsets.intersection((m.partition(),m.offset()) for m in again):
            raise ValueError("No overlap across restart")
        stream.project(path,again)
        for msg in {m.partition():m for m in again}.values():
            restarted.commit(message=msg,asynchronous=False)
        return sender,restarted,len(offsets.intersection((m.partition(),m.offset()) for m in again))
    except Exception:
        restarted.close()
        raise


def exercise(cfg):
    topic="ops7.drill."+uuid4().hex
    path=cfg.home/"platform.sqlite"
    journal=cfg.home/"observer.sqlite"
    client.initialize(journal)
    producer,consumer=stream.clients(cfg.bootstrap,topic,topic)
    try:
        with services(cfg) as children,client.gateway_client() as web,stack.http(8770) as api,stack.http(8781) as merchant:
            session=client.login(web,cfg.credential("customer"))
            key=cfg.credential("source-reports")
            sample=other_client.render(0)
            accepted=other_client.send(api,key,sample)
            duplicate=other_client.send(api,key,sample)
            if accepted.status_code!=202 or duplicate.json()["duplicate"]!=len(sample):
                raise ValueError("Duplicate intake not idempotent")
            # Disconnect just this harness' producer and consumer. No broker administration.
            consumer.close()
            del producer
            consumer=None
            disconnected=time.monotonic()
            ids=set()
            for i in range(60):
                time.sleep(max(0,disconnected+i-time.monotonic()))
                if time.monotonic()-disconnected-i>5:
                    raise RuntimeError("Host scheduling gap invalidated the load")
                stack.ensure_alive(children)
                if soak.traffic(api,key,i)!=100:
                    raise RuntimeError("Intake load not accepted")
                status,uid=client.drive(web,session,journal,client.Offer(time.time(),uuid4().hex))
                if status!=201 or uid in ids:
                    raise ValueError("Duplicate or lost checkout")
                ids.add(uid)
            time.sleep(max(0,disconnected+60-time.monotonic()))
            cutoff=time.time()
            start=time.monotonic()
            before=store.health(path,cutoff,100000)
            if before["pending"]<6000 or not before["degraded"]:
                raise RuntimeError("Queue outage not observed")
            producer,consumer=stream.clients(cfg.bootstrap,topic,topic)
            producer,consumer,overlap=replay_after_crash(path,producer,consumer,topic,cfg.bootstrap)
            while time.monotonic()-start<120:
                stream.relay(path,producer,topic)
                stream.consume(path,consumer)
                with store.connect(path) as db:
                    missing=db.execute("SELECT COUNT(*) FROM outbox o LEFT JOIN projection p ON o.seq=p.seq "
                                       "WHERE o.received<=? AND p.seq IS NULL",(cutoff,)).fetchone()[0]
                if not missing:
                    break
            recovery=time.monotonic()-start
            if missing or recovery>120:
                raise RuntimeError("Backlog did not drain within 120 seconds")
            client.collect(merchant,cfg.credential("observer"),cfg.credential("receipt-signing"),journal)
            with closing(sqlite3.connect(journal)) as db:
                for stage in ("accepted","completed"):
                    receipts=[r[0] for r in db.execute("SELECT order_id FROM receipts WHERE stage=?",(stage,))]
                    if len(receipts)!=60 or set(receipts)!=ids:
                        raise ValueError("Receipt mismatch")
        # Exporters may have flushed on shutdown. Reconcile the entire finite stream.
        for _ in range(50):
            stream.relay(path,producer,topic)
            stream.consume(path,consumer)
            with store.connect(path) as db:
                accepted,projected=db.execute("SELECT COUNT(*),COUNT(p.seq) FROM outbox o "
                                              "LEFT JOIN projection p ON o.seq=p.seq").fetchone()
            if accepted==projected:
                break
        if accepted!=projected:
            raise RuntimeError("Unaccounted shutdown events")
    finally:
        if consumer:
            try:
                consumer.close()
            except RuntimeError:
                pass  # The restarted client may have failed after the old client was closed.
    target=cfg.home/"snapshot"
    checksum=maintenance.backup(cfg.home,target)
    fresh=soak.isolated("restored")
    if fresh.registry()==cfg.registry():
        raise ValueError("Restore reused credentials")
    counts=maintenance.restore(target,fresh,checksum)
    with store.connect(fresh.home/"platform.sqlite") as db:
        audit.verify(db)
        if not db.execute("SELECT disabled FROM controls").fetchone()[0]:
            raise RuntimeError("Unsafe recovery")
        if db.execute("SELECT 1 FROM actions WHERE state!='closed'").fetchone():
            raise RuntimeError("Outstanding grants")
        if db.execute("SELECT 1 FROM inbox GROUP BY incident,transition,revision HAVING COUNT(*)>1").fetchone():
            raise RuntimeError("Duplicate page")
    return dict(cluster=stream.CLUSTER,disconnect_s=start-disconnected,recovery_s=recovery,accepted=accepted,
                projected=projected,replayed_offsets=overlap,orders=len(ids),queue_before=before["pending"],
                restored=counts,restore_mode="observe",rotated=True,passed=True)


def inputs(root):
    return dict(soak=evidence.verify(root/"soak",soak.inputs(root)),
                code=evidence.code("lab7.drill","ops7.maintenance","ops7.control","ops7.audit","ops7.leases"))


def run(root):
    return evidence.publish(root/"drill",inputs(root),lambda _:exercise(soak.isolated("drill")))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run"])
    parser.add_argument("--study",required=True)
    print(json.dumps(run(study_path(parser.parse_args().study))))
