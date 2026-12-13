"""Deterministic payment simulator. Never contacts a payment processor."""

from fastapi import HTTPException, Request

from .common import Purchase, application, fingerprint, initialize, require, transaction

SCHEMA = """
CREATE TABLE IF NOT EXISTS authorizations(
    request_key TEXT PRIMARY KEY, digest TEXT NOT NULL, amount INTEGER NOT NULL,
    result TEXT NOT NULL CHECK(result IN ('authorized','declined'))
);
"""


def authorize_once(path, purchase):
    digest = fingerprint(purchase.model_dump())
    with transaction(path) as db:
        row = db.execute("SELECT * FROM authorizations WHERE request_key=?", (purchase.key,)).fetchone()
        if row:
            if row["digest"] != digest:
                raise HTTPException(409, "Idempotency conflict")
            return {"result": row["result"], "amount": row["amount"]}
        result = "declined" if purchase.token == "decline" else "authorized"
        db.execute("INSERT INTO authorizations VALUES (?,?,?,?)",
                   (purchase.key, digest, purchase.amount, result))
    if purchase.token == "timeout_after_commit":
        raise HTTPException(504, "Simulated acknowledgement timeout")
    return {"result": result, "amount": purchase.amount}


def create_app(*, path, orders_digest):
    initialize(path, SCHEMA)
    app = application()

    @app.post("/authorizations")
    def authorize(request: Request, purchase: Purchase):
        require(request, orders_digest)
        return authorize_once(path, purchase)

    return app
