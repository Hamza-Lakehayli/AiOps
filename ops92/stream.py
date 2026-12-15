"""Opt-in loopback Kafka. The broker is a transport, not a source of authority."""

import json
import sqlite3
from threading import Thread
import time

from confluent_kafka import Consumer,KafkaException,Producer
from confluent_kafka.admin import AdminClient,NewTopic

from .outbox import Full,Outbox,encode
from .archive import Archive


BOOTSTRAP = "127.0.0.1:49092"
CLUSTER = "WqB9gh6tdx1huBzOAZeetA"
TOPIC = "aiops.telemetry.v1"
CONFIG = {"bootstrap.servers":BOOTSTRAP,"socket.timeout.ms":5000}


def connect(role,owner):
    admin = AdminClient(CONFIG)
    meta = admin.list_topics(timeout=6)
    if meta.cluster_id!=CLUSTER:
        raise ValueError("Wrong cluster")
    if TOPIC not in meta.topics:
        topic = NewTopic(TOPIC,num_partitions=1,replication_factor=1,
                         config={"retention.ms":"86400000","segment.ms":"3600000"})
        try:
            admin.create_topics([topic],request_timeout=8)[TOPIC].result(timeout=10)
        except KafkaException:
            if TOPIC not in admin.list_topics(timeout=5).topics:
                raise
    layout = admin.list_topics(TOPIC,timeout=6).topics[TOPIC].partitions
    if set(layout)!={0}:
        raise ValueError("Unexpected partition configuration")
    if role=="relay":
        return Producer({**CONFIG,"enable.idempotence":True,"acks":"all","message.timeout.ms":6000})
    consumer = Consumer({**CONFIG,"group.id":f"aiops.{role}.v1.{owner}",
                         "enable.auto.commit":False,"enable.auto.offset.store":False,
                         "auto.offset.reset":"earliest","session.timeout.ms":10000})
    consumer.subscribe([TOPIC])
    return consumer


def key(data):
    return encode([data["namespace"],data["contract"]])


class Stream:
    def __init__(self,monitor):
        self.monitor = monitor
        self.box = Outbox(monitor.db,clock=monitor.clock)
        self.archive = Archive(monitor.home/"telemetry-archive.sqlite",clock=monitor.clock)
        self.threads = []
        self.failed = False

    def submit(self,app,data,cursor):
        try:
            status = self.box.enqueue(app.key,data,cursor)
        except Full:
            return app.learner.base.reject("spool_full")
        except ValueError as exc:
            return app.learner.base.reject(str(exc))
        if status=="duplicate":
            return app.learner.base.reject("duplicate")
        self.monitor.metrics.depth += 1
        return dict(status=status,trigger=data["source_id"],authority=False)

    def archive_one(self,message):
        # Never hold the projection lock or a spool transaction while the
        # archive writer is busy. Each role owns its Kafka offsets.
        with self.box.db() as db:
            row = self.matched(db,message)
        if row is not None:
            self.archive.append(row)

    def pending(self,app):
        return bool(self.box.rows("app=? AND processed IS NULL",(app,),limit=1))

    def relay(self,producer):
        if self.box.rows("received<?",(self.box.clock()-self.box.retention,),limit=1):
            with self.box.db(True) as db:
                self.box.expire(db,self.box.clock())
        rows = self.box.rows("state='queued'")
        if not rows:
            return 0
        delivered = []
        for row in rows:
            data = json.loads(row["payload"])
            wire = encode(dict(owner=self.box.owner,seq=row["seq"],data=data))
            def ack(error,message,seq=row["seq"]):
                if error is None:
                    delivered.append(seq)
            producer.produce(TOPIC,key=key(data),value=wire,on_delivery=ack)
        outstanding = producer.flush(8)
        self.box.delivered(delivered)
        if outstanding or len(rows)!=len(delivered):
            raise RuntimeError("Incomplete relay")
        return len(delivered)

    def matched(self,db,message):
        try:
            wire = json.loads(message.value())
            if not isinstance(wire,dict) or wire.get("owner")!=self.box.owner:
                return None
            seq = wire["seq"]
            if type(seq)!=int or not 0<seq<2**63:
                return None
            row = db.execute("SELECT * FROM spool WHERE seq=?",(seq,)).fetchone()
            if not row or row["payload"]!=encode(wire["data"]) or message.key()!=key(wire["data"]):
                return None
            return row
        except (TypeError,KeyError,ValueError,RecursionError,OverflowError):
            return None

    def apply(self,message):
        """Acknowledge only byte-matched intake, after persisting cases and disposition together."""
        monitor = self.monitor
        started = time.monotonic()
        with monitor.lock:
            if self.failed:
                raise RuntimeError("Restart required")
            with self.box.db(True) as db:
                row = self.matched(db,message)
                if not row or row["processed"] is not None:
                    return
                data = json.loads(row["payload"])
                app = monitor.apps.get(row["app"])
                now = monitor.clock()
                if not app or app.learner.base.ref!=data["contract"]:
                    reason = "scope"
                elif not 0<=now-data["at"]<=min(app.policy["defaults"]["max_age_s"],monitor.freshness(app.key)):
                    reason = "historical"
                elif data["kind"] in ("business","change"):
                    reason = "unmapped"
                else:
                    reason = None
                if reason:
                    self.box.finish(db,row["seq"],reason,True)
                    status = "quarantined"
                else:
                    monitor.projection_db = db
                    try:
                        result = monitor.project(app,data)
                        status = result["status"]
                        self.box.finish(db,row["seq"],result.get("reason",status),status=="rejected")
                        if status=="rejected":
                            status = "quarantined"
                        db.commit()
                    except Exception:
                        # Never re-apply a partially changed in-memory projection.
                        self.failed = True
                        monitor.warnings["analysis"]="Projection interrompue. Redémarrage nécessaire."
                        raise
                    finally:
                        monitor.projection_db = None
            monitor.metrics.depth = max(0,monitor.metrics.depth-1)
            monitor.metrics.note(data["kind"],status,time.monotonic()-started,now-data["at"],"kafka")

    def consume(self,consumer,handler):
        messages = consumer.consume(128,timeout=.2)
        for message in messages:
            if message.error():
                raise KafkaException(message.error())
            handler(message)
        if messages:
            offsets = consumer.commit(message=messages[-1],asynchronous=False)
            if any(p.error for p in offsets):
                raise RuntimeError("Offset commit failed")
        return len(messages)

    def work(self,role,handler):
        m = self.monitor
        while not m.stop.is_set() and not self.failed:
            client = None
            try:
                client = connect(role,self.box.owner)
                while not m.stop.is_set() and not self.failed:
                    count = self.relay(client) if role=="relay" else self.consume(client,handler)
                    with m.lock:
                        m.warnings.pop(role,None)
                    if not count and role=="relay":
                        m.stop.wait(.1)
            except (KafkaException,TimeoutError,RuntimeError,ValueError,sqlite3.Error,BufferError):
                with m.lock:
                    if not self.failed:
                        m.warnings[role] = {"archive":"Archivage en attente de reprise.",
                                            "analysis":"Analyse Kafka en attente de reprise.",
                                            "relay":"Livraison Kafka en attente de reprise."}[role]
                m.stop.wait(1)
            finally:
                if client is not None and role!="relay":
                    client.close()

    def start(self):
        self.monitor.metrics.depth = self.box.status()["pending"]
        for role,handler in (("analysis",self.apply),("archive",self.archive_one),("relay",None)):
            thread = Thread(target=self.work,args=(role,handler),daemon=True,name="telemetry-"+role)
            self.threads.append(thread)
            thread.start()

    def join(self):
        for thread in self.threads:
            thread.join(12)
