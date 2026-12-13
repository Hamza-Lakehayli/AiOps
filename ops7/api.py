"""Loopback intake. No target, role or source identity is taken from a payload."""

import asyncio
import sqlite3
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import store, incidents, console, control
from .contracts import Batch, MAX_BYTES
from .identity import authorize, identify
from .profile import load_profile


def principal(request, action):
    if request.url.hostname not in ("127.0.0.1", "localhost"):
        raise HTTPException(403, "Local interface only")
    if request.method != "GET":
        origins = request.headers.getlist("origin")
        if origins and origins != [f"{request.url.scheme}://{request.headers['host']}"]:
            raise HTTPException(403, "Cross-origin request denied")
    fields = request.headers.getlist("authorization")
    actor = identify(fields[0], request.app.state.registry) if len(fields) == 1 else None
    if actor is None:
        raise HTTPException(401, "Authentication required")
    if not authorize(actor, action):
        raise HTTPException(403, "Insufficient scope")
    return actor


def create_app(*, profile=None, capacity=100000):
    profile = profile or load_profile()
    path = profile.home/"platform.sqlite"
    incidents.initialize(path)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None,lifespan=control.lifespan)
    app.state.registry = profile.registry()
    app.state.path = path
    app.state.profile = profile
    console.register(app, principal)
    control.register(app,principal)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request, _exc):
        return JSONResponse({"detail":"Invalid request"},status_code=422)

    @app.exception_handler(store.Refusal)
    async def refused(_request, exc):
        return JSONResponse({"detail":exc.reason},status_code=exc.status)

    @app.exception_handler(sqlite3.Error)
    async def unavailable(_request, _exc):
        return JSONResponse({"detail":"Storage unavailable"}, status_code=503)

    @app.get("/health/live")
    def live():
        return {"live": True}

    @app.get("/health/ready")
    def ready(request: Request):
        principal(request, "read")
        return store.health(path, time.time(), capacity)

    @app.post("/v1/telemetry", status_code=202)
    async def intake(request: Request):
        actor = principal(request, "ingest")
        if request.headers.get("content-type","").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(422, "Expected JSON")
        data = bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>MAX_BYTES:
                raise HTTPException(413, "Batch too large")
            data.extend(chunk)
        received = time.time()
        try:
            batch = Batch.model_validate_json(data)
            return await asyncio.to_thread(store.accept_batch, path, actor, batch, received, capacity)
        except PermissionError:
            status, reason = 403, "Wrong scope"
        except ValueError:
            status, reason = 422, "Invalid telemetry"
        except store.Refusal as exc:
            status, reason = exc.status, exc.reason
        if status in (403,409,422,503):
            with store.connect(path, write=True) as db:
                store.quarantine(db, data, reason, received)
        raise HTTPException(status, reason)

    return app
