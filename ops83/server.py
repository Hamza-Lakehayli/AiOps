"""Local investigation workspace. Demo and profile use mutually exclusive data sources."""

import argparse
from collections import OrderedDict
from contextlib import closing
from pathlib import Path
import sqlite3
from threading import BoundedSemaphore, Lock
import time
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field
import uvicorn

from lab82.demo import demo
from ops7.api import principal
from ops7.contracts import Strict
from ops7.identity import Principal, SHOP
from ops7.profile import ROOT, load_profile
from ops8.investigate import SCOPE, JOURNEY
from ops81.memory import digest
from ops82.investigate import run, verify
from ops82.report import render, TITLES
from .conversation import answer, PREDICATES

STATIC = Path(__file__).with_name("static")
DEMO = {
    "pool": ("Latence du paiement", "payments", "checkout_latency"),
    "entry_errors": ("Erreurs à la passerelle", "gateway", "checkout_errors"),
    "slow_worker": ("Retard de traitement", "fulfilment", "fulfilment_delay"),
    "ambiguous": ("Signaux contradictoires", "payments", "checkout_latency"),
    "orders": ("Commandes ralenties", "orders", "checkout_latency"),
    "surge": ("Pic de demande", "fulfilment", "fulfilment_delay"),
    "cpu": ("Pression CPU", "payments", "checkout_latency"),
    "broken_trace": ("Traces incomplètes", "gateway", "checkout_latency"),
    "order_errors": ("Erreurs de commande", "orders", "checkout_errors"),
    "authorization": ("Autorisation lente", "payments", "checkout_latency"),
    "gateway": ("Latence à l’entrée", "gateway", "checkout_latency"),
    "transient": ("Pointe passagère", "fulfilment", "fulfilment_delay"),
}
FAMILIES = dict(checkout_latency="Latence de commande", checkout_errors="Erreurs de commande",
                fulfilment_delay="Retard de traitement")


class Selection(Strict):
    uid: str = Field(pattern=r"^[a-z0-9_]{1,64}$")
    provider: Literal["off", "nvidia", "local"] = "off"
    mode: Literal["initial", "current"] = "initial"


class Bound(Strict):
    ref: str = Field(pattern=r"^[a-f0-9]{64}$")


class Question(Bound):
    text: str = Field(min_length=1, max_length=400)
    previous: str | None = Field(default=None, max_length=20)


class Correction(Bound):
    conclusion: str = Field(max_length=40)
    note: str = Field(min_length=4, max_length=500)
    revision: int = Field(ge=0)


def cases(home, actor, synthetic):
    if synthetic:
        return [dict(uid=k, name=v[0], service=v[1], family=v[2]) for k,v in DEMO.items()]
    path = home/"platform.sqlite"
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        rows = db.execute("""SELECT id,service,family,opened,state FROM incidents WHERE scope=? AND journey=?
            ORDER BY opened DESC LIMIT 100""", (actor.scope, JOURNEY))
        return [dict(uid=uid, name=FAMILIES[family], service=svc, family=family, opened=at, state=state)
                for uid,svc,family,at,state in rows if svc in actor.services and family in FAMILIES]


def history(home, uid, actor=None, change=None, report=None):
    path = home/"investigation-reviews.sqlite"
    if change is not None and actor.role != "operator":
        raise HTTPException(403, "Accès opérateur requis.")
    if change is None and not path.exists():
        return []
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        if change is not None:
            if (change.conclusion not in {"unknown", *(h["code"] for h in report["alternatives"])}
                    or len(change.note.strip()) < 4):
                raise HTTPException(422, "Choisir une hypothèse et préciser le motif.")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS reviews(
                uid TEXT, revision INTEGER, report TEXT, actor TEXT, at REAL, original TEXT,
                conclusion TEXT, note TEXT, PRIMARY KEY(uid,revision))""")
            version = db.execute("SELECT count(*) FROM reviews WHERE uid=?", (uid,)).fetchone()[0]
            if change.revision != version:
                raise HTTPException(409, "Une autre revue a été enregistrée. Rechargez le dossier.")
            db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?,?,?)",
                       (uid, version+1, change.ref, actor.name, time.time(), report["immediate"],
                        change.conclusion, change.note.strip()))
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE name='reviews'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            "SELECT * FROM reviews WHERE uid=? ORDER BY revision DESC LIMIT 50", (uid,))]


def create_app(*, profile=None, demo_home=None):
    synthetic = profile is None
    home = (demo_home or ROOT/"artifacts/v83/demo") if synthetic else profile.home
    if synthetic:
        home.mkdir(parents=True, exist_ok=True)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.state.registry = {} if synthetic else profile.registry()
    cache, lock = OrderedDict(), Lock()
    capacity = BoundedSemaphore(2)

    def access(request):
        if request.url.hostname not in ("localhost", "127.0.0.1"):
            raise HTTPException(403, "Accès local uniquement.")
        if request.method == "POST":
            origins = request.headers.getlist("origin")
            if origins and origins != [f"{request.url.scheme}://{request.headers['host']}"]:
                raise HTTPException(403, "Origine refusée.")
            if request.headers.get("content-type", "").split(";")[0] != "application/json":
                raise HTTPException(415, "JSON requis.")
        actor = Principal("démo", "operator", SHOP) if synthetic else principal(request, "read")
        if actor.scope != SCOPE or not SHOP <= actor.services:
            raise HTTPException(403, "Périmètre non autorisé.")
        return actor

    def bound(actor, ref):
        with lock:
            entry = cache.get((actor.name, ref))
        if not entry or time.monotonic()-entry[0] > 1800:
            raise HTTPException(409, "Enquête expirée. Rechargez le dossier.")
        return entry[1:]

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _exc):
        return JSONResponse({"detail":"Requête invalide."}, status_code=422)

    @app.exception_handler(sqlite3.Error)
    async def storage_error(_request, _exc):
        return JSONResponse({"detail":"Stockage local indisponible."}, status_code=503)

    @app.get("/")
    def index():
        return FileResponse(STATIC/"index.html", headers={"Cache-Control":"no-store",
            "Content-Security-Policy":"default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; img-src 'self' data:"})

    @app.get("/static/{name}")
    def asset(name: str):
        if name not in ("workspace.css", "workspace.js"):
            raise HTTPException(404)
        return FileResponse(STATIC/name, headers={"Cache-Control":"no-cache"})

    @app.get("/api/cases")
    def inbox(request: Request):
        actor = access(request)
        return JSONResponse(dict(demo=synthetic, user=actor.name, writable=actor.role == "operator",
                                 cases=cases(home, actor, synthetic), titles=TITLES, predicates=PREDICATES),
                            headers={"Cache-Control":"no-store"})

    @app.post("/api/report")
    def select(request: Request, selection: Selection):
        actor = access(request)
        uid = selection.uid
        if not any(item["uid"] == uid for item in cases(home, actor, synthetic)):
            raise HTTPException(404, "Incident introuvable.")
        if not capacity.acquire(blocking=False):
            raise HTTPException(429, "Deux enquêtes sont en cours. Réessayez dans un instant.")
        try:
            report = (demo(uid, selection.provider) if synthetic else
                      run(home, uid, selection.provider, selection.mode))
            verify(report)
            markdown = render(report)
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            raise HTTPException(422, "Enquête indisponible. Vérifiez les observations du profil.") from None
        finally:
            capacity.release()
        ref = digest([uid, selection.mode, report])
        with lock:
            cache[actor.name, ref] = time.monotonic(), uid, report
            cache.move_to_end((actor.name, ref))
            while len(cache) > 32:
                cache.popitem(last=False)
        return dict(ref=ref, report=report, markdown=markdown, reviews=history(home, uid))

    @app.post("/api/question")
    def ask(request: Request, question: Question):
        _, report = bound(access(request), question.ref)
        return answer(report, question.text, question.previous)

    @app.post("/api/review")
    def review(request: Request, correction: Correction):
        actor = access(request)
        uid, report = bound(actor, correction.ref)
        return dict(reviews=history(home, uid, actor, correction, report))

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", action="store_true", help="Use the authenticated V7 shop instead of synthetic cases")
    parser.add_argument("--port", type=int, default=8785)
    args = parser.parse_args()
    uvicorn.run(create_app(profile=load_profile() if args.profile else None),
                host="127.0.0.1", port=args.port, access_log=False)
