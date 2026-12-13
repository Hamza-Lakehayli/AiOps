"""Order service: write intent, call payment without a DB lock, then commit the job."""

import hmac
import json
import time
import uuid

import httpx
from fastapi import HTTPException, Request

from .common import Purchase, application, canonical, fingerprint, headers, initialize, require, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders(
    id TEXT PRIMARY KEY, request_key TEXT UNIQUE NOT NULL, digest TEXT NOT NULL,
    payload TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('pending','declined','accepted','completed')),
    accepted_at REAL, completed_at REAL
);
CREATE TABLE IF NOT EXISTS jobs(
    seq INTEGER PRIMARY KEY, order_id TEXT NOT NULL UNIQUE REFERENCES orders(id),
    owner TEXT, epoch INTEGER NOT NULL DEFAULT 0, expires REAL, finished INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS waiting ON jobs(finished,seq);
CREATE TABLE IF NOT EXISTS receipts(
    seq INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(id),
    stage TEXT NOT NULL, at REAL NOT NULL, UNIQUE(order_id,stage)
);
CREATE TRIGGER IF NOT EXISTS no_receipt_update BEFORE UPDATE ON receipts
BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
CREATE TRIGGER IF NOT EXISTS no_receipt_delete BEFORE DELETE ON receipts
BEGIN SELECT RAISE(ABORT,'immutable receipt'); END;
"""


def _response(order_id, status):
    if status == "declined":
        raise HTTPException(402, "Payment declined")
    # Idempotent POST returns the original acceptance, even after completion.
    return {"order_id": order_id, "status": "accepted"}


def submit_once(path, purchase, authorize, clock=time.time):
    payload = purchase.model_dump()
    digest = fingerprint(payload)
    with transaction(path) as db:
        row = db.execute("SELECT * FROM orders WHERE request_key=?", (purchase.key,)).fetchone()
        if row is None:
            order_id = uuid.uuid4().hex
            db.execute("INSERT INTO orders(id,request_key,digest,payload,status) VALUES(?,?,?,?,'pending')",
                       (order_id, purchase.key, digest, json.dumps(payload)))
        else:
            if digest != row["digest"]:
                raise HTTPException(409, "Idempotency conflict")
            order_id = row["id"]
            if row["status"] != "pending":
                return _response(order_id, row["status"])

    decision = authorize(payload)
    if decision not in ("authorized", "declined"):
        raise HTTPException(502, "Invalid payment result")
    with transaction(path) as db:
        status = db.execute("SELECT status FROM orders WHERE id=?", (order_id,)).fetchone()[0]
        if status == "pending":
            now = clock()
            status = "accepted" if decision == "authorized" else "declined"
            db.execute("UPDATE orders SET status=?,accepted_at=? WHERE id=?",
                       (status, now if status == "accepted" else None, order_id))
            if status == "accepted":
                db.execute("INSERT INTO jobs(order_id) VALUES(?)", (order_id,))
            db.execute("INSERT INTO receipts(order_id,stage,at) VALUES(?,?,?)", (order_id, status, now))
    return _response(order_id, status)


def get_status(path, order_id):
    with transaction(path, write=False) as db:
        result = db.execute("SELECT id AS order_id,status,accepted_at,completed_at FROM orders WHERE id=?",
                            (order_id,)).fetchone()
    if not result:
        raise HTTPException(404, "Unknown order")
    return dict(result)


def create_app(*, path, gateway_digest, observer_digest, signing_key, payments, orders_key):
    initialize(path, SCHEMA)
    app = application()

    def authorize(payload):
        try:
            response = payments.post("/authorizations", json=payload, headers=headers(orders_key))
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Payment unavailable") from exc
        if response.status_code != 200:
            code = response.status_code if response.status_code in (409, 504) else 503
            raise HTTPException(code, "Payment unresolved")
        return response.json()["result"]

    @app.post("/orders", status_code=201)
    def create(request: Request, purchase: Purchase):
        require(request, gateway_digest)
        return submit_once(path, purchase, authorize)

    @app.get("/orders/{order_id}")
    def status(request: Request, order_id: str):
        require(request, gateway_digest)
        return get_status(path, order_id)

    @app.get("/internal/receipts")
    def receipts(request: Request, after: int = 0):
        require(request, observer_digest)
        with transaction(path, write=False) as db:
            rows = db.execute("SELECT r.*, o.request_key FROM receipts r JOIN orders o ON o.id=r.order_id "
                              "WHERE r.seq>? ORDER BY r.seq LIMIT 100", (after,)).fetchall()
        return [{"receipt": dict(row), "tag": hmac.digest(signing_key.encode(), canonical(dict(row)),
                                                        "sha256").hex()} for row in rows]

    return app
