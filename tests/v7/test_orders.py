from concurrent.futures import ThreadPoolExecutor
import sqlite3

import pytest
from fastapi import HTTPException

from shop.common import Purchase, initialize, transaction
from shop.orders import SCHEMA, get_status, submit_once
from shop.worker import claim_next, complete_once, renew


def purchase(key="order-0001"):
    return Purchase(key=key, sku="mouse", quantity=1, token="accept")


def test_restart_between_intent_payment_and_job(tmp_path):
    path = tmp_path/"orders.db"
    initialize(path, SCHEMA)
    with pytest.raises(TimeoutError):
        submit_once(path, purchase(), lambda _: (_ for _ in ()).throw(TimeoutError()))
    with transaction(path) as db:
        assert db.execute("SELECT status FROM orders").fetchone()[0] == "pending"
        db.execute("CREATE TRIGGER crash BEFORE INSERT ON jobs BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        submit_once(path, purchase(), lambda _: "authorized")
    with transaction(path) as db:
        db.execute("DROP TRIGGER crash")
    initialize(path, SCHEMA)
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda _: submit_once(path, purchase(), lambda _: "authorized"), range(4)))
    assert all(r == replies[0] for r in replies)
    with pytest.raises(HTTPException) as exc:
        submit_once(path, purchase("order-0002"), lambda _: "declined")
    assert exc.value.status_code == 402
    with transaction(path, write=False) as db:
        assert db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] == 2


def test_fifo_race_and_expiry_fencing(tmp_path):
    path = tmp_path/"orders.db"
    initialize(path, SCHEMA)
    first = submit_once(path, purchase(), lambda _: "authorized", lambda: 1)
    with ThreadPoolExecutor(2) as pool:
        claims = list(pool.map(lambda name: claim_next(path, name, lambda: 2), ("a","b")))
    assert claims.count(None) == 1
    stale = next(c for c in claims if c)
    assert renew(path, stale, lambda: 16)
    assert claim_next(path, "b", lambda: 30) is None
    submit_once(path, purchase("order-0002"), lambda _: "authorized", lambda: 30)
    fresh = claim_next(path, "c", lambda: 31)
    assert stale.order_id == fresh.order_id == first["order_id"]
    assert not complete_once(path, stale, lambda: 32)
    assert complete_once(path, fresh, lambda: 32)
    assert not complete_once(path, fresh, lambda: 33)
    assert get_status(path, fresh.order_id)["accepted_at"] == 1
    assert submit_once(path, purchase(), lambda _: pytest.fail("second payment")) == first
