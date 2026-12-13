from threading import Event
import time

from fastapi.testclient import TestClient
import httpx

from lab7.other_client import render
from ops7.contracts import Batch
from ops7.profile import digest
from shop import gateway, orders, payments
from shop.common import headers
from shop.telemetry import Exporter, instrument, propagate


def test_trace_propagates_and_never_contains_credentials(tmp_path):
    exporters = {s:Exporter(s, "private-canary", tmp_path) for s in ("gateway","orders","payments")}
    def client(s, app):
        c = TestClient(instrument(app, exporters[s]))
        c.event_hooks["request"].append(propagate)
        return c
    with client("payments", payments.create_app(path=tmp_path/"pay", orders_digest=digest("orders"))) as pay:
        with client("orders", orders.create_app(path=tmp_path/"shop", gateway_digest=digest("gateway"),
                    observer_digest=digest("observer"),signing_key="signed",payments=pay,orders_key="orders")) as merchant:
            with client("gateway", gateway.create_app(customer_digest=digest("customer"), session_key="key",
                        orders=merchant, gateway_key="gateway")) as web:
                token = web.post("/session",headers=headers("customer")).json()["session"]
                response = web.post("/checkout", headers=headers(token),json=dict(
                    key="secret-order", sku="keyboard",quantity=1,token="accept"))
                assert response.status_code == 201
    spans = []
    for exporter in exporters.values():
        events = list(exporter.queue.queue)
        batch = Batch.model_validate(dict(schema=1, events=events))
        assert all(v not in batch.model_dump_json() for v in (token,"private-canary","secret-order"))
        spans.append(next(e.data for e in batch.events if e.kind=="span"))
        exporter.close()
    assert {s.trace_id for s in spans} == {response.headers["x-trace"]}
    assert [s.parent_id for s in spans] == [None, spans[0].span_id, spans[1].span_id]
    assert len(Batch.model_validate(dict(schema=1,events=render(0))).events) == 5


def test_slow_intake_does_not_block_emission(tmp_path):
    blocked, release = Event(), Event()
    def slow(_request):
        blocked.set()
        release.wait(3)
        return httpx.Response(202)
    client = httpx.Client(base_url="http://local",transport=httpx.MockTransport(slow))
    exporter = Exporter("gateway","fixture",tmp_path,limit=4,client=client)
    exporter.start()
    try:
        assert blocked.wait(1)
        start = time.monotonic()
        for _ in range(100):
            exporter.emit("log",level="info",code="started")
        assert time.monotonic()-start < 1 and exporter.drops >= 96
    finally:
        release.set()
        exporter.close()
    assert int(exporter.drop_file.read_text())>=96
