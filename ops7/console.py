"""Scope-bound incident queries. Only allowlisted aggregates reach the browser."""

from html import escape
import os
import json
from pathlib import Path
import time
from typing import Literal

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import Field

from . import incidents, store
from .contracts import Strict
from .identity import authorize

STATIC = Path(__file__).with_name("static")


class Transition(Strict):
    revision: int = Field(ge=1)
    idempotency_key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,64}$")
    state: Literal["acknowledged","investigating","monitoring"]


def incident(db,actor,uid):
    row = db.execute("SELECT * FROM incidents WHERE id=?",(uid,)).fetchone()
    if row is None or not authorize(actor,"read",row["service"],row["scope"]):
        raise HTTPException(404,"Incident introuvable")
    return dict(row)


def public(row):
    evidence = json.loads(row["evidence"])
    decision = evidence["decision"]
    safe = {k:decision[k] for k in ("family","tick","value","count","state","onset","confirmed","analysis")
            if k in decision}
    return dict(row,evidence={"decision":safe,"links":evidence["links"]})


def inbox(db,actor):
    marks = ",".join("?" for _ in actor.services)
    items = db.execute(f"""SELECT * FROM incidents WHERE scope=? AND service IN ({marks})
        ORDER BY state='resolved',severity='high' DESC,updated DESC,id LIMIT 100""",
                       (actor.scope,*actor.services))
    return [public(dict(row)) for row in items]


def timeline(db,actor,after,uid=None):
    if uid:
        incident(db,actor,uid)
    marks = ",".join("?" for _ in actor.services)
    clause = f"i.scope=? AND i.service IN ({marks})"
    params = [actor.scope,*actor.services]
    if uid:
        clause += " AND h.incident=?"
        params.append(uid)
    source = "incident_history h JOIN incidents i ON i.id=h.incident WHERE "+clause
    low,high = db.execute("SELECT MIN(h.seq), MAX(h.seq) FROM "+source,params).fetchone()
    reset = bool(after and (not high or after<low-1 or after>high))
    cursor = 0 if reset else after
    rows = db.execute("SELECT h.seq,h.incident,h.at,h.revision,h.actor,h.transition FROM "+source+
                      " AND h.seq>? ORDER BY h.seq LIMIT 100",(*params,cursor))
    items = [dict(r) for r in rows]
    return dict(events=items,resync_required=reset,after=items[-1]["seq"] if items else cursor,
                snapshot=inbox(db,actor) if reset else None)


def register(app,principal):
    path = app.state.path
    with store.connect(path,write=True) as db:
        db.execute("""CREATE INDEX IF NOT EXISTS deployment_time ON outbox(scope,received DESC,service)
                      WHERE json_extract(CAST(payload AS TEXT),'$.kind')='change'""")

    @app.get("/")
    def home(request: Request):
        if (STATIC/"index.html").is_file():
            return FileResponse(STATIC/"index.html",headers={"Cache-Control":"no-store"})
        if not request.headers.get("authorization"):
            return HTMLResponse("<html lang='fr'><h1>Incidents</h1><p>Accès local authentifié requis.</p></html>")
        actor = principal(request,"read")
        with store.connect(path) as db:
            items = inbox(db,actor)
        rows = "".join(f"<li>{escape(i['family'])} · {escape(i['state'])}</li>" for i in items)
        return HTMLResponse(f"<html lang='fr'><h1>Incidents</h1><ul>{rows}</ul></html>",
                            headers={"Cache-Control":"no-store"})

    @app.get("/static/{asset}")
    def asset_file(asset: str):
        if asset not in ("console.js","console.css") or not (STATIC/asset).is_file():
            raise HTTPException(404)
        return FileResponse(STATIC/asset)

    @app.get("/v1/services")
    def services(request: Request):
        actor = principal(request,"read")
        items = []
        recent = []
        marks = ",".join("?" for _ in actor.services)
        with store.connect(path) as db:
            for service in sorted(actor.services):
                last = db.execute("SELECT o.received FROM outbox o JOIN projection p ON o.seq=p.seq "
                                  "WHERE o.scope=? AND o.service=? ORDER BY o.received DESC LIMIT 1",
                                  (actor.scope,service)).fetchone()
                items.append(dict(service=service,last_received=last[0] if last else None))
            latest = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='runtime_state'").fetchone()
            snapshot = db.execute("SELECT snapshot FROM runtime_state WHERE scope=?",(actor.scope,)).fetchone() if latest else None
            if snapshot and "fulfilment" in actor.services:
                for row in db.execute("SELECT tick,snapshot FROM decisions WHERE scope=? AND tick>=? ORDER BY tick",
                                      (actor.scope,time.time()-600)):
                    item = json.loads(row["snapshot"])
                    recent.append(dict(tick=row["tick"],depth=item["depth"],age=item["age"]))
            signals = db.execute(f"""SELECT o.service,o.received,o.payload FROM outbox o
                  JOIN projection p ON p.seq=o.seq WHERE o.scope=? AND o.service IN ({marks})
                  AND o.received>=? AND json_extract(o.payload,'$.kind') IN ('span','change')
                  ORDER BY o.received DESC LIMIT 16""",(actor.scope,*actor.services,time.time()-60))
            traces = []
            for row in signals:
                event = json.loads(row["payload"])
                data = event["data"]
                traces.append(dict(service=row["service"],at=event["at"],operation=event["operation"],
                                    **{k:data[k] for k in ("trace_id","result","duration_ms","version") if k in data}))
            change = db.execute(f"""SELECT o.service,o.received,o.payload FROM outbox o
                  JOIN projection p ON p.seq=o.seq WHERE o.scope=? AND o.service IN ({marks})
                  AND json_extract(CAST(o.payload AS TEXT),'$.kind')='change'
                  ORDER BY o.received DESC LIMIT 1""",(actor.scope,*actor.services)).fetchone()
            disabled = db.execute("SELECT disabled FROM controls").fetchone()[0]
        deployment = None
        if change:
            event = json.loads(change["payload"])
            deployment = dict(service=change["service"],at=event["at"],version=event["data"]["version"])
        return dict(scope=actor.scope,role=actor.role,identity=actor.name,services=items,
                    mode="observe" if disabled else app.state.profile.requested_mode,disabled=bool(disabled),
                    context="fixture" if os.getenv("OPS7_FIXTURE")=="1" else "live_lab",recent=recent,traces=traces,
                    last_change=deployment,
                    snapshot=json.loads(snapshot[0]) if snapshot and "fulfilment" in actor.services else None)

    @app.get("/v1/incidents")
    def cases(request: Request):
        actor = principal(request,"read")
        with store.connect(path) as db:
            return {"incidents":inbox(db,actor)}

    @app.get("/v1/incidents/{uid}")
    def detail(request: Request,uid: str):
        actor = principal(request,"read")
        with store.connect(path) as db:
            return public(incident(db,actor,uid))

    @app.get("/v1/incidents/{uid}/timeline")
    def history(request: Request,uid: str,after: int=0):
        actor = principal(request,"read")
        with store.connect(path) as db:
            return timeline(db,actor,after,uid)

    @app.get("/v1/audit")
    def audit(request: Request,after: int=0):
        actor = principal(request,"read")
        with store.connect(path) as db:
            result = timeline(db,actor,after)
            actions = []
            if "fulfilment" in actor.services:
                for record in db.execute("SELECT payload FROM control_log ORDER BY seq DESC LIMIT 100"):
                    action = json.loads(record["payload"])
                    actions.append({k:action[k] for k in ("at","actor","event","reason")})
            return dict(result,actions=actions)

    @app.post("/v1/incidents/{uid}/transition")
    def change(request: Request,uid: str,body: Transition):
        actor = principal(request,"transition")
        return public(incidents.transition(path,actor,uid,body.revision,body.idempotency_key,body.state,time.time()))
