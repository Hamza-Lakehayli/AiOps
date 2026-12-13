"""Private contracts shared by the reference shop, independent of the monitoring system."""

from contextlib import contextmanager, closing
import hashlib
import hmac
import json
from pathlib import Path
import sqlite3
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

CATALOG = {"notebook": 500, "mouse": 1800, "keyboard": 4200}


class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: str = Field(pattern=r"^[a-zA-Z0-9_-]{8,64}$")
    sku: Literal["notebook", "mouse", "keyboard"]
    quantity: int = Field(ge=1, le=20)
    token: Literal["accept", "decline", "timeout_after_commit"]

    @property
    def amount(self):
        return CATALOG[self.sku] * self.quantity


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def fingerprint(data):
    return hashlib.sha256(canonical(data)).hexdigest()


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def require(request: Request, expected_digest: str):
    values = request.headers.getlist("authorization")
    token = values[0][7:] if len(values) == 1 and values[0].startswith("Bearer ") else ""
    if not token or not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), expected_digest):
        raise HTTPException(401, "Invalid service credential")


def application():
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid(_request, _exc):
        return JSONResponse({"detail": "Invalid input"}, status_code=422)

    @app.exception_handler(sqlite3.OperationalError)
    async def storage_error(_request, _exc):
        return JSONResponse({"detail": "Storage unavailable"}, status_code=503)

    @app.get("/health/live")
    def live():
        return {"live": True}

    return app


def initialize(path: Path, schema: str):
    with closing(sqlite3.connect(path, timeout=2)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
            raise ValueError("Incompatible shop schema")
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("BEGIN IMMEDIATE;\n" + schema + "\nPRAGMA user_version=1; COMMIT;")


@contextmanager
def transaction(path, *, write=True):
    with closing(sqlite3.connect(path, timeout=1)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
