from contextlib import closing
import hashlib
import sqlite3
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from lab7 import client
from shop import gateway, orders, payments, worker


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def test_journey_and_independent_receipts(tmp_path):
    shop_db = tmp_path/"shop.db"
    journal = tmp_path/"observer.db"
    client.initialize(journal)
    pay = payments.create_app(path=tmp_path/"pay.db", orders_digest=digest("merchant"))
    with TestClient(pay) as payment:
        for iteration in range(2):
            merchant = orders.create_app(path=shop_db, gateway_digest=digest("gw"), observer_digest=digest("observer"),
                                         signing_key="signed", payments=payment, orders_key="merchant")
            with TestClient(merchant) as service:
                web = gateway.create_app(customer_digest=digest("test"), session_key="key", orders=service, gateway_key="gw")
                with TestClient(web) as browser:
                    session = client.login(browser, "test")
                    def buy(key, token="accept", quantity=1):
                        return client.drive(browser, session, journal, client.Offer(time.time(), key, token, quantity=quantity))
                    code, order_id = buy("sample-01", "timeout_after_commit")
                    assert code == 201
                    if iteration == 0:
                        original = order_id
                        assert buy("sample-01", quantity=2)[0] == 409
                        assert buy("sample-02", "decline")[0] == 402
                        assert worker.complete_once(shop_db, worker.claim_next(shop_db, "primary"))
                    assert order_id == original
                    assert browser.get(f"/orders/{order_id}").status_code == 401
                    assert client.status(browser, session, journal, order_id) == "completed"
                    assert service.get("/internal/receipts", headers=session).status_code == 401
                    if iteration == 0:
                        with pytest.raises(ValueError):
                            client.collect(service, "observer", "wrong", journal)
                    assert client.collect(service, "observer", "signed", journal) == 3
    with closing(sqlite3.connect(journal)) as db:
        assert db.execute("SELECT COUNT(*) FROM attempts WHERE code=504").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM receipts WHERE stage='completed'").fetchone()[0] == 1


def test_unreachable_checkout_is_still_counted(tmp_path):
    journal = tmp_path/"client.db"
    client.initialize(journal)
    def timeout(_request):
        raise httpx.ReadTimeout("offline")
    with httpx.Client(transport=httpx.MockTransport(timeout), base_url="http://test") as gateway_client:
        assert client.drive(gateway_client, {}, journal, client.Offer(0, "unreachable")) == (504, None)
    with closing(sqlite3.connect(journal)) as db:
        assert db.execute("SELECT COUNT(*),COUNT(DISTINCT request_key) FROM attempts").fetchone() == (2,1)
