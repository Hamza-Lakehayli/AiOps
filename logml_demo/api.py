"""Loopback-only FastAPI app for the BGL Kafka replay presentation."""

from __future__ import annotations

from contextlib import asynccontextmanager
import json
from asyncio import to_thread
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

from .service import EVENT_PAGE_LIMIT, RunService, ServiceError
from .prevention_lab import PreventionLab


STATIC_DIR = Path(__file__).parent / "static"
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


def _require_loopback(request: Request) -> None:
    host = request.url.hostname
    if host not in LOCAL_HOSTS:
        raise HTTPException(status_code=403, detail="Cette interface accepte uniquement les requêtes locales.")


async def _require_local_json(request: Request) -> dict:
    _require_loopback(request)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type application/json requis.")
    origin = request.headers.get("origin")
    host = request.headers.get("host", "")
    expected_origin = f"{request.url.scheme}://{host}"
    if origin and origin != expected_origin:
        raise HTTPException(status_code=403, detail="Origine cross-site refusée.")
    try:
        body = await request.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Corps JSON invalide.") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Un objet JSON est requis.")
    return body


def _service_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except ServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def create_app(service: RunService | None = None) -> FastAPI:
    run_service = service or RunService()
    lab = PreventionLab()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            lab.shutdown()
            run_service.shutdown(timeout=5.0)

    app = FastAPI(
        title="Rejeu BGL",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.run_service = run_service
    app.state.prevention_lab = lab

    @app.get("/", include_in_schema=False)
    async def index():
        path = STATIC_DIR / "index.html"
        if not path.is_file():
            raise HTTPException(status_code=503, detail="Interface en cours de préparation.")
        return FileResponse(path, media_type="text/html; charset=utf-8")

    @app.get("/static/{asset_name}", include_in_schema=False)
    async def static_asset(asset_name: str):
        if asset_name not in {"demo.css", "demo.js"}:
            raise HTTPException(status_code=404, detail="Fichier statique introuvable.")
        path = STATIC_DIR / asset_name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Fichier statique introuvable.")
        media_type = "text/css; charset=utf-8" if asset_name.endswith(".css") else "text/javascript; charset=utf-8"
        return FileResponse(path, media_type=media_type)

    @app.get("/api/health")
    async def health(request: Request):
        _require_loopback(request)
        return run_service.health()

    @app.get("/worker-report", include_in_schema=False)
    async def worker_report(request: Request):
        _require_loopback(request)
        path = STATIC_DIR.parent.parent / "docs" / "worker-warning-results.md"
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Le rapport worker est indisponible.")
        return FileResponse(path, media_type="text/plain; charset=utf-8")

    @app.get("/api/prevention/summary")
    def prevention_summary(request: Request):
        _require_loopback(request)
        return _service_call(lab.summary)

    @app.get("/api/prevention/runs/current")
    async def prevention_current(request: Request):
        _require_loopback(request)
        return lab.current()

    @app.post("/api/prevention/runs", status_code=202)
    async def prevention_start(request: Request):
        body = await _require_local_json(request)
        if set(body) != {"example"} or type(body["example"]) is not str:
            raise HTTPException(status_code=422, detail="Un identifiant d’exemple est requis.")
        return await to_thread(_service_call, lab.start, body["example"])

    @app.post("/api/prevention/runs/{run_id}/stop", status_code=202)
    async def prevention_stop(run_id: str, request: Request):
        if await _require_local_json(request):
            raise HTTPException(status_code=422, detail="Aucun paramètre attendu.")
        return _service_call(lab.stop, run_id)

    @app.get("/api/continuous")
    def inventory(request: Request):
        _require_loopback(request)
        return run_service.continuous_status()

    @app.post("/api/continuous/reset")
    async def reset(request: Request):
        if await _require_local_json(request)!={"confirm":"rewind"}:
            raise HTTPException(422,"Confirmation requise.")
        return await to_thread(_service_call,run_service.rewind)

    @app.post("/api/runs", status_code=202)
    async def start_run(request: Request):
        body = await _require_local_json(request)
        if body.get("source")=="bgl-continuous":
            rate = body.get("rate",200)
            if (body.keys()-{"source","mode","rate"} or body.get("mode")!="monitor"
                    or type(rate)!=int or rate not in (50,200,500)):
                raise HTTPException(422,"Mode ou vitesse de rejeu invalide.")
            return await to_thread(_service_call,run_service.start,mode="monitor",source="bgl-continuous",rate=rate)
        if body.keys() - {"mode", "source", "scenario"} or any(type(value) is not str for value in body.values()):
            raise HTTPException(status_code=422, detail="Paramètres de rejeu invalides.")
        result = _service_call(run_service.start, mode=body.get("mode", "models"),
                               source=body.get("source", "bgl"), scenario_name=body.get("scenario"))
        return JSONResponse(status_code=202, content=result)

    @app.get("/api/runs/current")
    async def current_run(request: Request):
        _require_loopback(request)
        return run_service.current()

    @app.get("/api/runs/{run_id}/events")
    async def run_events(
        run_id: str,
        request: Request,
        after: int = Query(default=-1, ge=-1),
        limit: int = Query(default=EVENT_PAGE_LIMIT, ge=1),
    ):
        _require_loopback(request)
        return _service_call(run_service.get_events, run_id, after, limit)

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str, request: Request):
        _require_loopback(request)
        return _service_call(run_service.get_run, run_id)

    @app.post("/api/runs/{run_id}/stop", status_code=202)
    async def stop_run(run_id: str, request: Request):
        if await _require_local_json(request):
            raise HTTPException(status_code=422, detail="Cette action n’accepte aucun paramètre.")
        result = _service_call(run_service.stop, run_id)
        return JSONResponse(status_code=202, content=result)

    @app.get("/api/benchmark")
    async def benchmark(request: Request):
        _require_loopback(request)
        return _service_call(run_service.benchmark)

    return app


app = create_app()
