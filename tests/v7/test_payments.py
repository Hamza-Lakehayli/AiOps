from concurrent.futures import ThreadPoolExecutor
import hashlib

from fastapi.testclient import TestClient

from shop import gateway, payments
from shop.common import headers, transaction

ORDER = dict(key="checkout-001", token="accept", sku="mouse", quantity=2)
AUTH = headers("orders")


def test_session_catalog_and_wrong_principal():
    app = gateway.create_app(customer_digest=hashlib.sha256(b"customer").hexdigest(), session_key="test")
    with TestClient(app) as client:
        assert client.post("/session", headers=AUTH).status_code == 401
        token = client.post("/session", headers=headers("customer")).json()["session"]
        assert len(client.get("/products", headers=headers(token)).json()) == 3
        assert client.get("/products", headers=headers(token+"x")).status_code == 401


def test_payment_race_decline_conflict_and_lost_ack(tmp_path):
    path = tmp_path/"payments.sqlite"
    def client():
        return TestClient(payments.create_app(path=path, orders_digest=hashlib.sha256(b"orders").hexdigest()))
    with client() as c:
        def pay(body):
            return c.post("/authorizations", headers=AUTH, json=body)
        assert c.post("/authorizations", json=ORDER).status_code == 401
        assert pay(dict(ORDER, amount=1)).status_code == 422
        with ThreadPoolExecutor(4) as pool:
            responses = list(pool.map(pay, [ORDER]*4))
        assert all(r.json() == {"result":"authorized", "amount":3600} for r in responses)
        assert pay(dict(ORDER, quantity=1)).status_code == 409
        assert pay(dict(ORDER, key="declined", token="decline")).json()["result"] == "declined"
        timed = dict(ORDER, key="ambiguous", token="timeout_after_commit")
        assert pay(timed).status_code == 504
    with client() as c:
        assert pay(timed).json()["result"] == "authorized"
    with transaction(path, write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM authorizations").fetchone()[0] == 3
