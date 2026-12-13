"""Independent client clock and signed receipt journal. No application DB access."""

from contextlib import closing
from dataclasses import asdict, dataclass
import hmac
import json
import sqlite3
import time

import httpx


@dataclass(frozen=True)
class Offer:
    at: float
    key: str
    token: str = "accept"
    sku: str = "mouse"
    quantity: int = 1


def bearer(value):
    return {"Authorization": "Bearer "+value}


def gateway_client():
    return httpx.Client(base_url="http://127.0.0.1:8780", timeout=2, trust_env=False)


def initialize(path):
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS attempts(
            id INTEGER PRIMARY KEY, request_key TEXT, offered REAL, sent REAL, returned REAL,
            duration_ms REAL, code INTEGER, order_id TEXT
        );
        CREATE TABLE IF NOT EXISTS receipts(
            seq INTEGER PRIMARY KEY, request_key TEXT, order_id TEXT, stage TEXT, at REAL, tag TEXT
        );
        CREATE TABLE IF NOT EXISTS status_reads(order_id TEXT, at REAL, code INTEGER, status TEXT);
        PRAGMA user_version=1;
        """)


def login(gateway, customer_key):
    response = gateway.post("/session", headers=bearer(customer_key))
    response.raise_for_status()
    session = bearer(response.json()["session"])
    gateway.get("/products", headers=session).raise_for_status()
    return session


def drive(gateway, session, path, offer):
    payload = asdict(offer)
    scheduled = payload.pop("at")
    if scheduled > time.time():
        time.sleep(max(0, scheduled-time.time()))
    for _ in range(2):
        sent, start = time.time(), time.monotonic()
        try:
            result = gateway.post("/checkout", headers=session, json=payload)
            code = result.status_code
            order_id = result.json().get("order_id") if code == 201 else None
        except httpx.HTTPError:
            code, order_id = 504, None
        elapsed = time.monotonic()-start
        if elapsed >= 2:
            code, order_id, elapsed = 504, None, 2
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("INSERT INTO attempts(request_key,offered,sent,returned,duration_ms,code,order_id) "
                       "VALUES(?,?,?,?,?,?,?)", (offer.key, scheduled, sent, sent+elapsed, elapsed*1000, code, order_id))
        if code < 500:
            break
    return code, order_id


def status(gateway, session, path, order_id):
    response = gateway.get("/orders/"+order_id, headers=session)
    state = response.json().get("status")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO status_reads VALUES(?,?,?,?)", (order_id, time.time(), response.status_code, state))
    return state


def collect(orders, observer_key, signing_key, path):
    """Only advance the durable receipt cursor after validating the complete page."""
    with closing(sqlite3.connect(path)) as db:
        after = db.execute("SELECT COALESCE(MAX(seq),0) FROM receipts").fetchone()[0]
        while True:
            response = orders.get("/internal/receipts", params={"after": after}, headers=bearer(observer_key))
            response.raise_for_status()
            page = response.json()
            with db:
                for item in page:
                    row = item["receipt"]
                    payload = json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
                    tag = hmac.digest(signing_key.encode(), payload, "sha256").hex()
                    if not hmac.compare_digest(tag, item["tag"]) or row["seq"] != after+1:
                        raise ValueError("Invalid receipt signature or sequence")
                    db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)",
                               (row["seq"], row["request_key"], row["order_id"], row["stage"], row["at"], tag))
                    after = row["seq"]
            if len(page) < 100:
                return after
