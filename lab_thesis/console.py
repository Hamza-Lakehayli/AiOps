"""Loopback-only supervisor view, with a fresh, separate investigation workspace."""

import argparse
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Event,Lock,Thread
import time
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException,Request
from fastapi.responses import FileResponse,JSONResponse
from pydantic import Field
import uvicorn

from ops7.contracts import Strict
from ops84.policy import compile_policy
from ops86.server import create_app,STATIC
from .renderer import PAGES
from .run import OUTPUT,exercise,write
from .workload import expected

HERE = Path(__file__).parent
LABELS = {"control":"Témoin","protected":"Protégé"}
DOCUMENT = """Service rendu v3
Queue depth: 80 jobs.
Oldest age: 90 seconds.
Error MEMORY_PRESSURE: Utilisation de la mémoire du travailleur supérieure à 90 %.
Error SCRATCH_PRESSURE: Occupation du volume temporaire supérieure à 90 %.
Error WORKER_LOST: Arrêt du travailleur constaté par le superviseur.
Check: Comparer la progression des reçus aux limites mesurées du travailleur.
"""


class Start(Strict):
    family: Literal["memory","scratch","queue","healthy"]
    seed: int = Field(ge=0,le=2147483647)


class Stop(Strict):
    attempt: str = Field(pattern=r"^[0-9a-f]{32}$")


class Session:
    def __init__(self,monitor):
        self.monitor = monitor
        self.lock = Lock()
        self.cancel = Event()
        self.current = None
        self.thread = None
        self.seeds = set()
        self.receipts = {}
        doc = monitor.home/"renderer.md"
        doc.write_text(DOCUMENT,encoding="utf8")
        for key,name in LABELS.items():
            monitor.register(key,name,None,compile_policy([doc],"thesis/lab/orders/"+key))

    def start(self,data):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise HTTPException(409,"Un essai est déjà en cours.")
            if data.seed in self.seeds or 5100<=data.seed<=5109 or 5200<=data.seed<=5204:
                raise HTTPException(409,"Choisissez une nouvelle graine hors campagne réservée.")
            self.seeds.add(data.seed)
            self.cancel = Event()
            attempt = uuid4().hex
            self.current = dict(attempt=attempt,family=data.family,seed=data.seed,state="starting",
                                lanes={},events=[],created=datetime.now(timezone.utc).isoformat())
            self.receipts.clear()
            m = self.monitor
            with m.lock:
                for records in (m.incidents,m.active,m.logs,m.confirmations,m.streaks,m.onsets):
                    records.clear()
                for key in LABELS:
                    app = m.apps[key]
                    app.samples.clear()
                    app.last.clear()
                    app.learner.base.events.clear()
                    app.learner.active.clear()
                    app.learner.total = 0
            self.thread = Thread(target=self.run,args=(data,attempt),daemon=False)
            self.thread.start()
            return dict(attempt=attempt)

    def stop(self,attempt):
        with self.lock:
            if not self.current or self.current["attempt"]!=attempt or self.current["state"] not in ("starting","running"):
                raise HTTPException(409,"Aucun essai correspondant en cours.")
            self.cancel.set()
            self.current["state"] = "stopping"
            return dict(stopping=True)

    def run(self,data,attempt):
        folder = OUTPUT/attempt
        try:
            result = exercise(data.family,data.seed,folder,publish=self.publish,stop=self.cancel)
            with self.lock:
                state = "stopped" if self.cancel.is_set() else "invalid" if result.get("invalid") else "completed"
                self.current.update(state=state,result=result)
                write(folder/"display.json",self.current)
        except Exception:
            with self.lock:
                self.current.update(state="invalid",result=dict(invalid="Échec de la vérification ou de l’isolation."))

    def mirror(self,key,frame,lost):
        """Only observed counters, threshold crossings and witnessed exits reach the UI monitor."""
        m = self.monitor
        app = m.apps[key]
        code = None
        if lost:
            code = "WORKER_LOST"
        elif frame["elapsed"]-frame["measured"]>5:
            return
        elif frame["scratch"]>.9*frame["scratch_limit"]:
            code = "SCRATCH_PRESSURE"
        elif frame["memory"]>.9*frame["memory_limit"]:
            code = "MEMORY_PRESSURE"
        event = dict(namespace=app.policy["namespace"],service="rendu",version="v3",id=uuid4().hex,
                     at=m.clock(),queue_depth=frame["accepted_orders"]-frame["completed"],oldest_age_s=frame["oldest"])
        if code:
            event["code"] = code
        m.ingest(app,event)

    def publish(self,run,i,identity,protected,frame,control):
        target = control.targets[i]
        key = "protected" if i==protected else "control"
        latest = frame.get("latest")
        if latest and self.receipts.get(key)!=latest[0]:
            name,digest,preview,count,_ = latest
            job = next(j for j in run.offers if j.key==name)
            if (count!=PAGES[self.current["family"]] or digest!=job.digest() or preview!=expected(job,count)):
                raise ValueError("Incorrect report")
            self.receipts[key] = name
        self.mirror(key,frame,bool(target.exit))
        with self.lock:
            if self.cancel.is_set():
                return
            self.current.update(state="running",uid=run.uid,utc=run.utc,offered=sum(j.at<=frame["elapsed"] for j in run.offers))
            failure = None
            if target.exit:
                failure = ("Mémoire épuisée" if target.exit["oom"] else "Volume saturé" if target.exit["enospc"]
                           else "Arrêt non classé")
            lane = dict(pid=identity[1],started=identity[2],failure=failure,
                        exit_code=target.exit["exit_code"] if target.exit else None,
                        received=time.monotonic(),receipt=self.receipts.get(key),**{k:frame[k] for k in
                        ("memory","memory_limit","scratch","scratch_limit","accepted_orders","completed",
                         "oldest","elapsed","measured","streaming","reserve","reserve_done")})
            self.current["lanes"][key] = lane
            events = []
            for n,observed in enumerate(control.targets):
                who = "protected" if n==protected else "control"
                for e in observed.watch.events+observed.timeline:
                    events.append(dict(e,lane=who))
            events.extend(dict(kind=kind,at=at,lane="protected") for kind,at in control.history)
            self.current["events"] = sorted(events,key=lambda e:e["at"])

    def snapshot(self):
        with self.lock:
            data = deepcopy(self.current)
        if data:
            for lane in data["lanes"].values():
                since = time.monotonic()-lane.pop("received") if data["state"]=="running" else 0
                lane["age"] = max(0,lane["elapsed"]-lane["measured"]+since)
        return dict(trial=data,authority=False)


def workspace(home,port=18794,advisor="off"):
    app = create_app(home,port,collect=False,advisor=advisor)
    session = Session(app.state.monitor)
    app.state.trial = session

    @app.middleware("http")
    async def trial_scope(request:Request,call_next):
        path = request.url.path
        if request.method=="GET" and path=="/":
            if request.headers.get("host") not in (f"127.0.0.1:{port}",f"localhost:{port}"):
                return JSONResponse({"detail":"Accès local requis."},status_code=403)
            return FileResponse(HERE/"trial.html",headers={"Cache-Control":"no-store",
                "Content-Security-Policy":"default-src 'self'; img-src data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"})
        if request.method!="GET" and not (request.method=="POST" and (
                path in ("/api/trial/start","/api/trial/stop") or
                re.fullmatch(r"/api/incidents/([a-f0-9]{32}|compare)/ask",path))):
            return JSONResponse({"detail":"Essai en lecture seule."},status_code=403)
        return await call_next(request)

    @app.get("/workspace")
    def incidents():
        return FileResponse(STATIC/"index.html")

    @app.get("/trial.js")
    def script():
        return FileResponse(HERE/"trial.js",media_type="text/javascript")

    @app.get("/trial.css")
    def style():
        return FileResponse(HERE/"trial.css",media_type="text/css")

    @app.get("/api/trial")
    def snapshot():
        return session.snapshot()

    @app.post("/api/trial/start")
    def start(body:Start):
        return session.start(body)

    @app.post("/api/trial/stop")
    def stop(body:Stop):
        return session.stop(body.attempt)
    return app


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=18794)
    parser.add_argument("--advisor",choices=["off","local","nvidia"],default="off")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        lab = workspace(Path(tmp),args.port,args.advisor)
        try:
            uvicorn.run(lab,host="127.0.0.1",port=args.port,access_log=False)
        finally:
            session = lab.state.trial
            session.cancel.set()
            if session.thread:
                session.thread.join()
