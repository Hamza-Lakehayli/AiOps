"""Customer-facing gateway for a local shop with synthetic identities only."""

import hashlib
import hmac
import secrets
import time

from fastapi import HTTPException, Request

from .common import CATALOG, application, require


def create_app(*, customer_digest, session_key):
    app = application()

    def sign(payload):
        return hmac.new(session_key.encode(), payload.encode(), hashlib.sha256).hexdigest()

    def customer(request):
        values = request.headers.getlist("authorization")
        token = values[0][7:] if len(values) == 1 and values[0].startswith("Bearer ") else ""
        payload, _, signature = token.rpartition(".")
        expires, _, _nonce = payload.partition(".")
        if (not signature.isascii() or not hmac.compare_digest(signature, sign(payload))
                or not expires.isdecimal() or int(expires) <= time.time()):
            raise HTTPException(401, "Invalid or expired session")
        return "lab-customer"

    @app.post("/session")
    def session(request: Request):
        require(request, customer_digest)
        payload = f"{int(time.time())+3600}.{secrets.token_hex(16)}"
        return {"session": f"{payload}.{sign(payload)}", "expires_in": 3600}

    @app.get("/products")
    def products(request: Request):
        customer(request)
        return [{"sku": sku, "cents": cents} for sku, cents in CATALOG.items()]

    return app
