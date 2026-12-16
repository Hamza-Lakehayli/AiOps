"""One loopback operations console, with an optional authenticated V7 bridge."""

import argparse
import base64
from contextlib import asynccontextmanager, closing
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Thread
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import Field
import uvicorn

from ops7.api import principal
from ops7.contracts import Strict
from ops7.identity import SHOP
from ops7.profile import ROOT, load_profile
from ops8 import nvidia
from ops82.investigate import run
from ops82.report import render
from ops83.server import cases
from ops84.policy import compile_policy
from ops931.profiles import assemble,documents
from ops952.queues import QueueMonitor
from ops933.coverage import coverage
from ops933.simulation import simulate
from yaml import YAMLError
from ops87.onboard import compile_documents
from ops87.otel import normalize
from ops9.results import summary as prevention_summary
from ops92.metrics import vector
from .agent import endpoint
from .compare import assist, compare
from .guidance import cited_case, provenance
from .impact import evidence as impact_evidence
from .investigate import analysis, answer, recommend
from .monitor import http_policy
from .shop import ShopForecast, ShopInvestigations, case_observations

STATIC = Path(__file__).with_name("static")


class Registration(Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")
    name: str = Field(min_length=1,max_length=64)
    url: str | None = None
    threshold: int = Field(default=500,ge=10,le=60000)
    namespace: str | None = None
    documents: dict[str,str] | None = None
    discover: bool = False
    service: str | None = Field(default=None,pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    release: str | None = Field(default=None,pattern=r"^v?[0-9][a-zA-Z0-9._-]{0,62}$")
    api_version: str | None = Field(default=None,pattern=r"^[a-zA-Z0-9._-]{1,64}$")
    timeout_ms: int | None = Field(default=None,ge=1,le=3600000)
    revision: str | None = Field(default=None,pattern=r"^[a-f0-9]{32}$")


class Review(Strict):
    ref: str = Field(pattern="^[a-f0-9]{64}$")
    decision: Literal["healthy","reject"]


class Decision(Strict):
    decision: Literal["approved","declined"]


class CaseReview(Strict):
    revision: int = Field(ge=0)
    cause: Literal["relation_lock","other","withdraw"]
    action: Literal["none","configuration","capacity","code","other"] = "none"
    outcome: Literal["unverified","improved","unchanged","worse"] = "unverified"


class LabScenario(Strict):
    scenario: Literal["pressure","stall","benign"]


class LabDecision(Strict):
    decision: Literal["approved","declined","stop"]


class Query(Strict):
    provider: Literal["off","local","nvidia"] = "off"
    question: str = Field(default="",max_length=400)
    previous: str | None = Field(default=None,max_length=32)


class GroupQuery(Strict):
    ids: list[str] = Field(min_length=2,max_length=5)
    question: str = Field(min_length=1,max_length=400)
    provider: Literal["off","local","nvidia"]


class Forwarded(Strict):
    event: dict
    cursor: dict


class Simulation(Strict):
    operation_id: str = Field(pattern="^[0-9a-f]{64}$")


def compile_registration(data):
    if not data.documents or not data.namespace or len(data.documents) > 12:
        raise ValueError("Indiquez une URL locale ou des documents et leur périmètre.")
    with TemporaryDirectory() as tmp:
        paths = []
        for name, encoded in data.documents.items():
            if not re.fullmatch(r"[\w .-]{1,120}\.(md|txt|pdf|docx|yaml|yml|json)",name,re.I):
                raise ValueError("Nom du document invalide.")
            path = Path(tmp)/name
            if (os.name == "nt" and os.path.isreserved(name)) or path.exists():
                raise ValueError("Nom réservé ou en double.")
            path.write_bytes(base64.b64decode(encoded, validate=True))
            paths.append(path)
        return documents(paths,data.namespace,compile_documents if data.discover else compile_policy)


def create_app(home=None, port=8790, *, profile=None, collect=True, advisor="off",sandbox=None,prometheus=(),transport="direct",offline=False,keycloak=False,container=False):
    auth = None
    if keycloak:
        from ops961.auth import Keycloak
        auth = Keycloak(port,container)
    if offline and (profile or advisor!="off" or sandbox):
        raise ValueError("Édition hors ligne incompatible avec ces options.")
    if sandbox is not None and (profile is not None or home is None):
        raise ValueError("Le laboratoire exige un espace isolé sans boutique.")
    workspace = home or ROOT/"artifacts/live"
    marker = workspace/".keycloak-required"
    if auth:
        workspace.mkdir(parents=True,exist_ok=True)
        marker.touch(exist_ok=True)
    elif marker.exists():
        raise ValueError("Cet espace requiert Keycloak. Démarrez avec --keycloak.")
    monitor = QueueMonitor(workspace,port,advisor=advisor,transport=transport)
    simulation_slot = BoundedSemaphore(1)

    @asynccontextmanager
    async def lifespan(_app):
        thread = Thread(target=monitor.run, daemon=True)
        worker = Thread(target=monitor.investigate, daemon=True)
        worker.start()
        if monitor.stream:
            monitor.stream.start()
        if collect:
            thread.start()
        try:
            yield
        finally:
            monitor.stop.set()
            if sandbox is not None:
                sandbox.close()
            monitor.ready.set()
            if monitor.stream:
                monitor.stream.join()
            worker.join(1)
            if collect:
                thread.join(6)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.monitor = monitor
    app.state.registry = profile.registry() if profile else {}
    shadow = ShopForecast(profile.home, monitor.stop) if profile else None
    shop_reports = ShopInvestigations(profile.home,monitor.stop,advisor) if profile else None
    capacity = BoundedSemaphore(2)
    qualification = prevention_summary()

    @app.middleware("http")
    async def scope(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return JSONResponse({"detail":"Accès local requis."},status_code=403)
        if request.url.path.startswith("/api/"):
            origins = request.headers.getlist("origin")
            if ((origins and origins != ["http://"+host]) or request.headers.get("x-aiops") != "live"
                    or request.headers.get("sec-fetch-site") not in (None,"same-origin","none")):
                return JSONResponse({"detail":"Origine refusée."},status_code=403)
            if request.method == "POST":
                size = request.headers.get("content-length", "")
                limit = 12*1024*1024 if request.url.path in ("/api/apps","/api/preview","/api/drafts") else 16384
                if "/v1/" in request.url.path:
                    limit = 512*1024
                if not size.isdigit() or len(size)>9 or int(size)>limit:
                    return JSONResponse({"detail":"Requête trop grande."},status_code=413)
                if request.headers.get("content-type","").split(";")[0] != "application/json":
                    return JSONResponse({"detail":"JSON requis."},status_code=415)
        response = await auth.guard(request) if auth else None
        if response is None:
            response = await call_next(request)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _exc):
        return JSONResponse({"detail":"Vérifiez les champs du formulaire."}, status_code=422)

    @app.exception_handler(sqlite3.Error)
    async def database(_request, _exc):
        return JSONResponse({"detail":"Stockage indisponible. Réessayez."}, status_code=503)

    def application(key):
        item = monitor.apps.get(key)
        if item is None:
            raise HTTPException(404,"Application introuvable.")
        return item

    def case(uid):
        item = monitor.incidents.get(uid)
        if item is None:
            raise HTTPException(404,"Incident introuvable.")
        return item

    @app.get("/")
    def index():
        return FileResponse(STATIC/"index.html")

    @app.get("/static/{name}")
    def asset(name: str):
        if name not in ("live.css","live.js","operator.js","signals.js","forecast-example.json"):
            raise HTTPException(404)
        return FileResponse(STATIC/name)

    @app.get("/health/live")
    def health():
        return dict(live=True)

    @app.get("/metrics")
    def metrics():
        if monitor.stream:
            state = monitor.stream.box.status()
            monitor.metrics.depth = state["pending"]
            monitor.metrics.dropped = state["dropped"]
        return PlainTextResponse(monitor.metrics.render(),media_type="text/plain; version=0.0.4")

    @app.post("/api/apps/{key}/prometheus")
    def prometheus_export(key: str, payload: dict):
        item = application(key)
        if key not in prometheus or item.config["url"]:
            raise HTTPException(403,"Source Prometheus non autorisée.")
        try:
            batch = vector(item.policy,payload,monitor.clock())
        except (ValueError,KeyError,TypeError,OverflowError):
            monitor.metrics.note("metrics","rejected")
            raise HTTPException(422,"Série ambiguë, périmée ou hors contrat.") from None
        results = [monitor.ingest(item,e) for e in batch]
        return dict(statuses=[r["status"] for r in results],authority=False)

    def readiness():
        if offline:
            return dict(nvidia_configured=False,chat_provider="off",offline=True)
        configured = nvidia.status()=="configured"
        return dict(nvidia_configured=configured,
                    chat_provider="local" if advisor=="local" or not configured else "nvidia")

    @app.get("/api/live")
    def snapshot(request: Request):
        return dict(**monitor.snapshot(), **readiness(), shop_enabled=bool(profile),
                    account=getattr(request.state,"account",None),
                    sandbox=sandbox.snapshot() if sandbox is not None else None,
                    qualification=qualification)

    if sandbox is not None:
        @app.post("/api/lab/queue")
        def prepare_trial(data: LabScenario):
            try:
                return sandbox.propose(data.scenario)
            except ValueError as exc:
                raise HTTPException(409,str(exc)) from None

        @app.post("/api/lab/queue/{uid}")
        def decide_trial(uid: str, data: LabDecision):
            try:
                return sandbox.decide(uid,data.decision)
            except ValueError as exc:
                raise HTTPException(409,str(exc)) from None

    @app.post("/api/preview")
    @app.post("/api/apps")
    @app.post("/api/drafts")
    def register(data: Registration, request: Request):
        try:
            base = compile_registration(data) if data.documents else None
            with monitor.lock:
                draft = monitor.draft(data.key)
                if data.revision!=(draft and draft["revision"]):
                    raise HTTPException(409,"Brouillon modifié. Rouvrez-le depuis Applications.")
                if draft and not base:
                    base = draft["base"]
                    if data.namespace!=base["namespace"]:
                        raise HTTPException(422,"Périmètre modifié : importez à nouveau les documents.")
                if base:
                    policy = assemble(base,data)
                    if request.url.path=="/api/drafts":
                        return monitor.save_draft(data,base)
                elif data.url and not any((data.service,data.release,data.timeout_ms,data.api_version,
                                            data.namespace,request.url.path=="/api/drafts")):
                    endpoint(data.url)
                    policy = http_policy(data.key,data.threshold)
                else:
                    raise ValueError("source")
                if request.url.path.endswith("preview"):
                    return policy
                return monitor.register(data.key,data.name,None if base else data.url,policy)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, YAMLError, OverflowError) as exc:
            messages = {"release_conflict":"La version déployée contredit le service documenté.",
                        "one_spec":"Importez une seule spécification OpenAPI par profil.",
                        "missing_mapping":"Indiquez le service associé à la limite.",
                        "without_spec":"La correspondance manuelle nécessite un fichier OpenAPI.",
                        "duplicate_timeout":"Le délai est déjà défini dans les documents."}
            if str(exc) in messages:
                raise HTTPException(422,messages[str(exc)]) from None
            raise HTTPException(422,"Vérifiez l’adresse locale, les déclarations, le périmètre et les doublons.") from None

    @app.delete("/api/drafts/{key}")
    def discard(key: str,revision: str):
        if not monitor.discard(key,revision):
            raise HTTPException(409,"Brouillon absent ou modifié.")
        return dict(removed=True)

    @app.get("/api/apps/{key}")
    def app_detail(key: str):
        with monitor.lock:
            item = application(key)
            return dict(**item.config, transport=transport, samples=list(item.samples)[-450:], inbox=f"inbox/{key}.jsonl",
                        topology=item.graph.snapshot(item.policy,monitor.clock()),
                        contract=item.learner.base.ref)

    @app.get("/api/apps/{key}/coverage")
    def coverage_view(key: str):
        with monitor.lock:
            item = application(key)
            return coverage(item,monitor.active.values(),monitor.clock())

    @app.post("/api/apps/{key}/simulate")
    def simulate_operation(key: str, data: Simulation):
        if not simulation_slot.acquire(blocking=False):
            raise HTTPException(429,"Une simulation est déjà en cours.")
        try:
            with monitor.lock:
                item = application(key)
                policy = deepcopy(item.policy)
            result = simulate(policy,item.learner.base.ref,data.operation_id)
            with monitor.lock:
                if application(key) is not item:
                    raise HTTPException(409,"Profil modifié. Actualisez la couverture.")
            return result
        except ValueError:
            raise HTTPException(422,"Opération inconnue ou version manquante.") from None
        finally:
            simulation_slot.release()

    @app.get("/api/apps/{key}/history")
    def history(key: str, until: float | None=None, uid: str | None=None):
        try:
            return monitor.history(key,until,uid)
        except KeyError:
            raise HTTPException(404,"Application introuvable.") from None
        except ValueError:
            raise HTTPException(422,"Horodatage historique invalide.") from None

    @app.delete("/api/apps/{key}")
    def remove(key: str):
        try:
            monitor.remove(key)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from None
        return dict(removed=True)

    @app.post("/api/apps/{key}/events")
    def ingest(key: str, event: dict):
        return submit(key,event)

    @app.post("/api/apps/{key}/forward")
    def forwarded(key: str, body: Forwarded):
        if not monitor.stream:
            raise HTTPException(409,"Transport Kafka requis.")
        return submit(key,body.event,body.cursor)

    def submit(key,event,cursor=None):
        item = application(key)
        if item.config["url"]:
            raise HTTPException(409,"Ce service est réservé aux sondes HTTP.")
        result = monitor.ingest(item,event,cursor=cursor)
        if result["status"] == "rejected":
            if result["reason"]=="spool_full":
                raise HTTPException(503,"File locale pleine.")
            raise HTTPException(422,result["reason"])
        return dict(status=result["status"],event=result["trigger"],authority=False)

    @app.post("/api/apps/{key}/v1/{kind}")
    def otlp(key: str, kind: Literal["traces","logs","metrics"], payload: dict):
        item = application(key)
        if item.config["url"]:
            raise HTTPException(409,"Cette application utilise une sonde HTTP.")
        try:
            now = monitor.clock()
            batch = normalize(item.policy,kind,payload,now)
            with monitor.lock:
                item.graph.check([span for _,span,_ in batch if span],now)
                refused = 0
                for event,span,wait in batch:
                    result = monitor.ingest(item,event,span=span,lock_wait=wait)
                    refused += result["status"] == "rejected"
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError):
            monitor.metrics.note(kind,"rejected")
            raise HTTPException(422,"Lot OTLP incompatible : périmètre, version, mesure ou horodatage.") from None
        if refused:
            field = {"traces":"rejectedSpans","logs":"rejectedLogRecords","metrics":"rejectedDataPoints"}[kind]
            return {"partialSuccess":{field:str(refused), "errorMessage":"Duplicate or rejected observations"}}
        return {}

    @app.get("/api/apps/{key}/learning")
    def learning(key: str):
        item = application(key)
        with monitor.lock:
            recent = item.learning()
            return dict(**item.learner.journal.inspect(), recent=recent)

    @app.post("/api/apps/{key}/review")
    def review(key: str, data: Review):
        item = application(key)
        try:
            version = item.learner.journal.review(data.ref,data.decision)
        except ValueError:
            raise HTTPException(409,"Fenêtre non admissible ou déjà examinée.") from None
        return dict(revision=version,authority=False)

    @app.get("/api/incidents/{uid}")
    def incident(uid: str):
        with monitor.lock:
            item = cited_case(case(uid))
            source = monitor.apps.get(item["app"])
            probe = bool(source and source.config["url"])
            return dict(**item, analysis=analysis(item),memories=monitor.memories(item),
                        provenance=provenance(item,probe),
                        impact_preview=impact_evidence(dict(item,probe=probe))[0],
                        **readiness(),
                        review=monitor.review_state(item,monitor.clock()) if item.get("proposal") else None)

    @app.post("/api/incidents/{uid}/verification")
    def verification(uid: str,data: CaseReview):
        try:
            return monitor.review_case(uid,data)
        except ValueError:
            raise HTTPException(409,"Dossier indisponible, modifié ou conclusion non étayée.") from None

    @app.post("/api/prevention/{uid}")
    def decide(uid: str, data: Decision):
        try:
            return monitor.decide(uid,data.decision)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from None

    @app.delete("/api/incidents/{uid}/conversation")
    def erase_conversation(uid: str):
        with monitor.lock:
            case(uid)
            monitor.remember(uid,None)
        return dict(cleared=True)

    @app.post("/api/incidents/compare/ask")
    def ask_group(data: GroupQuery):
        if offline and data.provider!="off":
            raise HTTPException(403,"Cette édition utilise les règles locales.")
        if (not data.question.strip() or len(set(data.ids))!=len(data.ids)
                or any(not re.fullmatch("[a-f0-9]{32}",uid) for uid in data.ids)):
            raise HTTPException(422,"Sélection ou question invalide.")
        def version(item):
            return item.get("revision",0),item["resolved"],item.get("current_signal"),item.get("contradicted")
        with monitor.lock:
            items = []
            for uid in data.ids:
                original = case(uid)
                source = monitor.apps.get(original["app"])
                if original["app"]!="host" and not source:
                    raise HTTPException(404,"Dossier inaccessible.")
                item = deepcopy({k:v for k,v in original.items() if k!="conversation"})
                item["probe"] = bool(source and source.config["url"])
                items.append(item)
        result = monitor.metrics.advisor(assist(compare(items,data.question.strip()),data.provider,capacity))
        with monitor.lock:
            if any(i["id"] not in monitor.incidents or version(i)!=version(monitor.incidents[i["id"]]) for i in items):
                raise HTTPException(409,"Sélection modifiée. Reposez la question.")
        return result

    @app.post("/api/incidents/{uid}/ask")
    def ask(uid: str, data: Query):
        if offline and data.provider!="off":
            raise HTTPException(403,"Cette édition utilise les règles locales.")
        with monitor.lock:
            item = cited_case(case(uid))
            source = monitor.apps.get(item["app"])
            item["probe"] = bool(source and source.config["url"])
            if item["app"] == "host" and monitor.host.samples:
                latest = monitor.host.samples[-1]
                if 0 <= monitor.clock()-latest["at"] <= 10:
                    item["current"] = latest.get(item["service"])
        use_model = data.provider!="off"
        if use_model and not capacity.acquire(blocking=False):
            raise HTTPException(429,"Analyse en cours. Réessayez.")
        try:
            if data.question:
                result = monitor.metrics.advisor(answer(item,data.question,data.provider,data.previous))
                if result["topic"] not in ("unknown","action"):
                    monitor.remember(uid,item.get("revision",0),result)
                return result
            return monitor.metrics.advisor(recommend(item,data.provider))
        except ValueError as exc:
            raise HTTPException(409,"Conversation modifiée. Rouvrez le dossier.") from exc
        finally:
            if use_model:
                capacity.release()

    def shop_actor(request):
        if not profile:
            raise HTTPException(404,"Connecteur inactif.")
        actor = principal(request,"read")
        if not SHOP <= actor.services:
            raise HTTPException(403,"Accès refusé.")
        return actor

    @app.get("/api/shop")
    def shop(request: Request):
        actor = shop_actor(request)
        items = cases(profile.home,actor,False)
        latest = None
        path = profile.home/"platform.sqlite"
        if path.is_file():
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='runtime_state'").fetchone():
                    row = db.execute("SELECT snapshot FROM runtime_state WHERE scope=?", (actor.scope,)).fetchone()
                    if row:
                        snap = json.loads(row[0])
                        latest = {k:snap[k] for k in ("tick","depth","age","payment_p95","checkout_errors","forecast","quality")}
                        latest["stale"] = not 0<=time.time()-latest["tick"]<=15
                if items:
                    case_observations(db,items,actor.scope)
        forecast = shadow.snapshot() if latest and not latest["stale"] else dict(status="stale")
        shadow.attach(items)
        return dict(cases=shop_reports.snapshot(items),latest=latest,shadow=forecast,authority=False)

    @app.post("/api/shop/{uid}")
    def shop_case(uid: str, data: Query, request: Request):
        actor = shop_actor(request)
        if not any(c["uid"] == uid for c in cases(profile.home,actor,False)):
            raise HTTPException(404,"Dossier introuvable.")
        if not capacity.acquire(blocking=False):
            raise HTTPException(429,"Analyse en cours.")
        try:
            return dict(markdown=render(run(profile.home,uid,data.provider)),authority=False)
        finally:
            capacity.release()

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--shop", action="store_true", help="Enable authenticated V7 bridge")
    parser.add_argument("--keycloak",action="store_true",help="Exiger une connexion Keycloak")
    parser.add_argument("--advisor", choices=["off","nvidia","local"], default="off",
                        help="Optional automatic check prioritization for new incidents")
    parser.add_argument("--prometheus-app",action="append",default=[],help="Application autorisée à importer un vecteur local")
    parser.add_argument("--transport",choices=["direct","kafka"],default="direct")
    args = parser.parse_args()
    uvicorn.run(create_app(port=args.port, profile=load_profile() if args.shop else None,advisor=args.advisor,
                           prometheus=args.prometheus_app,transport=args.transport,keycloak=args.keycloak),
                host="127.0.0.1", port=args.port, access_log=False)
