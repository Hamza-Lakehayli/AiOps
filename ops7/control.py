"""Local review workflow. All control inputs except revision and intent are server-owned."""

from contextlib import asynccontextmanager
import json
import os
import sqlite3
from threading import Event,Thread
import time
from typing import Literal

from fastapi import HTTPException,Request
from pydantic import Field

from . import audit,console,incidents,leases,policy,store
from .contracts import Strict
from .proposals import propose
from .verify_action import post_check,read_summary


class Intent(Strict):
    revision: int = Field(ge=1)
    idempotency_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,64}$")
    reason: Literal["review","approved","declined","operator_stop","emergency"]


class Worker(Strict):
    session: str = Field(pattern=r"^[0-9a-f]{32}$")
    permit: str | None = Field(default=None,pattern=r"^[0-9a-f]{32}$")
    epoch: int | None = Field(default=None,ge=1)


def public(action):
    return {k:v for k,v in action.items() if k not in ("permit","request_id","policy")}


def snapshot(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='runtime_state'").fetchone():
        return {}
    row = db.execute("SELECT snapshot FROM runtime_state WHERE scope='pilot/lab'").fetchone()
    return json.loads(row[0]) if row else {}


def gate_for(cfg):
    from lab7.workloads import study_path
    root = study_path(os.getenv("OPS7_STUDY","pilot02"))
    if not (root/"soak/seal.json").exists():
        return policy.Qualification("",("missing_evidence",))
    return policy.qualification(root,cfg.private)


def review(db,actor,uid,revision):
    case = console.incident(db,actor,uid)
    if case["revision"]!=revision:
        raise store.Refusal(409,"Obsolete incident revision")
    if case["service"]!="fulfilment" or case["family"]!="fulfilment_delay":
        raise store.Refusal(403,"Read-only service")
    return case


def _monitor(app,stop):
    while not stop.wait(1):
        try:
            cfg = app.state.profile
            now = time.time()
            with store.connect(app.state.path) as db:
                data = snapshot(db)
            signal = data.get("forecast") or {}
            gate = gate_for(cfg) if signal.get("warning") else None
            with store.connect(app.state.path,write=True) as db:
                leases.reconcile(db,now)
                for old in db.execute("SELECT * FROM incidents WHERE severity='advisory' AND state!='resolved' "
                                      "AND opened<=?",(now-90,)).fetchall():
                    case = dict(old,state="resolved",revision=old["revision"]+1,updated=now)
                    incidents._save(db,case,"predictor","expired")
                row = db.execute("SELECT * FROM actions WHERE state='active'").fetchone()
                if row and not 0<=now-app.state.last_contact<10:
                    leases.revoke(db,row["id"],"controller",now,"lost_contact")
                if gate and gate.eligible and not app.state.control_error:
                    _forecast_case(db,gate,data,now,cfg.requested_mode,0<=now-app.state.last_contact<10)
        except (sqlite3.Error,ValueError,store.Refusal):
            app.state.control_error = True


def _forecast_case(db,gate,data,now,mode,ready):
    """Forecast tickets are independent of confirmed incidents and their page counts."""
    tick = data["forecast"]["tick"]
    uid = f"forecast-{tick}"
    if db.execute("SELECT 1 FROM incidents WHERE id=?",(uid,)).fetchone():
        return
    reason = policy.authorize(gate,policy.TARGET,mode,data,now,approved=True,ready=ready)
    case = dict(id=uid,scope="pilot/lab",journey=uid,family="fulfilment_delay",service="fulfilment",
                owner="on-call",severity="advisory",state="open",revision=1,opened=now,updated=now,last_page=now,
                evidence=json.dumps(dict(decision={"state":"forecast","tick":tick,"analysis":data["analysis"]},
                                         links=[])))
    incidents._save(db,case,"predictor","forecast")
    if mode=="automatic_lab" and reason is None and not db.execute("SELECT disabled FROM controls").fetchone()[0]:
        action = leases.request(db,gate,data,uid,1,"agent",uid,now,ready,mode)
        leases.issue(db,gate,data,action["id"],"policy",now,ready,mode)


@asynccontextmanager
async def lifespan(app):
    stop = Event()
    with store.connect(app.state.path,write=True) as db:
        leases.reconcile(db,time.time(),restart=True)
    thread = Thread(target=_monitor,args=(app,stop),daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(2)
        with store.connect(app.state.path,write=True) as db:
            leases.reconcile(db,time.time(),restart=True)


def register(app,principal):
    path,cfg = app.state.path,app.state.profile
    leases.initialize(path)
    app.state.last_contact = 0
    app.state.control_error = False
    with store.connect(path,write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS command_receipts(
            actor TEXT,key TEXT,intent TEXT,result TEXT,PRIMARY KEY(actor,key))""")
        db.execute("""CREATE TABLE IF NOT EXISTS verification(
            permit TEXT PRIMARY KEY,session TEXT,baseline TEXT,empty INTEGER,last_sample REAL,outcome TEXT)""")

    @app.get("/v1/incidents/{uid}/proposal")
    def proposal(request: Request,uid: str):
        actor = principal(request,"read")
        gate = gate_for(cfg)
        with store.connect(path) as db:
            case = console.incident(db,actor,uid)
            local = case["service"]=="fulfilment" and case["family"]=="fulfilment_delay"
            current = snapshot(db) if local else {}
            decision = propose(current)
            disabled = bool(db.execute("SELECT disabled FROM controls").fetchone()[0])
            reason = policy.authorize(gate,policy.TARGET if local else "",cfg.requested_mode,current,
                                      time.time(),approved=True,disabled=disabled or app.state.control_error,
                                      ready=0<=time.time()-app.state.last_contact<10)
            rows = db.execute("""SELECT a.*,v.outcome FROM actions a LEFT JOIN verification v ON a.permit=v.permit
                               WHERE incident=? ORDER BY created DESC LIMIT 10""",(uid,))
            return dict(disposition=decision.disposition,reason=decision.reason,denied=reason,
                        evidence=decision.evidence,gates=gate.reasons,actions=[public(dict(r)) for r in rows],
                        disabled=disabled,mode=cfg.requested_mode)

    def mutate(actor,cmd,uid,body):
        now = time.time()
        intent = json.dumps([cmd,uid,body.revision,body.reason])
        gate = gate_for(cfg) if cmd in ("request","approve") else None
        with store.connect(path,write=True) as db:
            old = db.execute("SELECT intent,result FROM command_receipts WHERE actor=? AND key=?",
                             (actor.name,body.idempotency_key)).fetchone()
            if old:
                if old["intent"]!=intent:
                    raise store.Refusal(409,"Idempotency conflict")
                return json.loads(old["result"])
            ready = 0<=now-app.state.last_contact<10 and not app.state.control_error
            if cmd=="disable":
                leases.disable(db,actor.name,now)
                reply = {"disabled":True}
            elif cmd=="request":
                review(db,actor,uid,body.revision)
                current = snapshot(db)
                signal = current.get("forecast") or {}
                if gate.eligible and uid!=f"forecast-{signal.get('tick')}":
                    raise store.Refusal(409,"Forecast no longer current")
                reply = public(leases.request(db,gate,current,uid,body.revision,actor.name,
                                              body.idempotency_key,now,ready,cfg.requested_mode))
            else:
                action = leases.get(db,uid)
                if cmd=="stop":
                    console.incident(db,actor,action["incident"])
                else:
                    review(db,actor,action["incident"],body.revision)
                    if action["state"]!="requested" or action["revision"]!=body.revision:
                        raise store.Refusal(409,"Request no longer pending")
                if cmd=="approve":
                    reply = public(leases.approve(db,gate,snapshot(db),uid,actor.name,now,ready,cfg.requested_mode))
                else:
                    reply = public(leases.revoke(db,uid,actor.name,now,cmd))
            db.execute("INSERT INTO command_receipts VALUES(?,?,?,?)",
                       (actor.name,body.idempotency_key,intent,json.dumps(reply)))
            return reply

    def apply(actor,cmd,uid,body):
        try:
            return mutate(actor,cmd,uid,body)
        except store.Refusal as exc:
            with store.connect(path,write=True) as db:
                audit.append(db,time.time(),actor.name,"refused",reason=exc.reason)
            raise
        except ValueError as exc:
            app.state.control_error = True
            raise HTTPException(503,"Invalid local evidence") from exc

    @app.post("/v1/incidents/{uid}/request")
    def propose_action(request: Request,uid: str,body: Intent):
        return apply(principal(request,"request"),"request",uid,body)

    @app.post("/v1/actions/{uid}/{cmd}")
    def action(request: Request,uid: str,cmd: Literal["approve","reject","stop"],body: Intent):
        return apply(principal(request,cmd),cmd,uid,body)

    @app.post("/v1/control/disable")
    def emergency(request: Request,body: Intent):
        return apply(principal(request,"disable"),"disable",None,body)

    @app.post("/internal/standby/{cmd}")
    def standby(request: Request,cmd: Literal["claim","renew","release"],body: Worker):
        principal(request,cmd)
        now = time.time()
        if cmd=="claim":
            if body.permit or body.epoch:
                raise HTTPException(422,"Unexpected permit")
            app.state.last_contact=now
        if app.state.control_error and cmd!="release":
            return {"grant":None}
        with store.connect(path,write=True) as db:
            leases.reconcile(db,now)
            if cmd=="claim":
                if not db.execute("SELECT 1 FROM actions WHERE state='scheduled' AND due<=?",(now,)).fetchone():
                    return {"grant":None}
                signed = read_summary(cfg.home/"witness.json",cfg.credential("receipt-signing"),now)
                if post_check(signed,signed,0)!="monitoring":
                    return {"grant":None}
                row = leases.claim(db,gate_for(cfg),snapshot(db),now,cfg.requested_mode)
                db.execute("INSERT INTO verification VALUES(?,?,?,0,?,?)",
                           (row["permit"],body.session,json.dumps(signed),signed["at"],"monitoring"))
            else:
                row = db.execute("""SELECT a.*,v.baseline,v.empty,v.last_sample FROM actions a JOIN verification v
                    ON a.permit=v.permit WHERE a.state='active' AND a.permit=? AND a.epoch=? AND v.session=?""",
                                 (body.permit,body.epoch,body.session)).fetchone()
                if not row:
                    raise HTTPException(409,"Expired lease")
                if cmd=="release":
                    leases.revoke(db,row["id"],"standby",now,"released")
                    return {"grant":None}
                audit.verify(db)
                current = snapshot(db)
                signed = read_summary(cfg.home/"witness.json",cfg.credential("receipt-signing"),now)
                elapsed = (signed["at"]-row["started"]) if signed else 0
                outcome = post_check(json.loads(row["baseline"]),signed,elapsed)
                empty = row["empty"]
                if signed and signed["at"]>row["last_sample"]:
                    empty = empty+1 if signed["pending"]==0 else 0
                    db.execute("UPDATE verification SET empty=?,last_sample=?,outcome=? WHERE permit=?",
                               (empty,signed["at"],outcome,row["permit"]))
                    if outcome!="monitoring":
                        audit.append(db,now,"verifier","post_check",reason=outcome)
                if (outcome in ("inconclusive","worse","no_improvement") or empty>=2
                        or now-app.state.last_contact>=10 or now<row["started"]
                        or not 0<=now-current.get("tick",0)<=10 or not policy.healthy(current)
                        or any(not current.get("heartbeats",{}).get(s)
                               or not 0<now-current["heartbeats"][s]<=10 for s in policy.SHOP)):
                    reason = "two_empty" if empty>=2 else outcome if outcome in (
                        "worse","inconclusive","no_improvement") else "safety_stop"
                    leases.revoke(db,row["id"],"verifier",now,reason)
                    return {"grant":None}
            app.state.last_contact=now
            return {"grant":dict(permit=row["permit"],epoch=row["epoch"],expires=row["expires"],session=body.session)}
