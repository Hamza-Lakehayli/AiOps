"""Customer-facing gateway for a local shop with synthetic identities only."""

import hashlib
import hmac
import secrets
import time

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from .common import CATALOG, Purchase, application, headers, require


def create_app(*, customer_digest, session_key, orders=None, gateway_key=None):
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

    def call_orders(request, method, path, **kwargs):
        customer(request)
        if orders is None or not gateway_key:
            raise HTTPException(503, "Orders unavailable")
        try:
            response = orders.request(method, path, headers=headers(gateway_key), **kwargs)
        except httpx.HTTPError as exc:
            raise HTTPException(503, "Orders unavailable") from exc
        return JSONResponse(response.json(), status_code=response.status_code)

    @app.post("/checkout")
    def checkout(request: Request, purchase: Purchase):
        return call_orders(request, "POST", "/orders", json=purchase.model_dump())

    @app.get("/orders/{order_id}")
    def status(request: Request, order_id: str):
        if len(order_id) != 32 or any(c not in "0123456789abcdef" for c in order_id):
            raise HTTPException(404, "Unknown order")
        return call_orders(request, "GET", f"/orders/{order_id}")

    return app
