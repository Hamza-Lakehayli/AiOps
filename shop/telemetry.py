"""Best-effort, bounded shop instrumentation. Checkout never waits for the monitor."""

from contextvars import ContextVar
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from threading import Event, Lock, Thread
import time
from uuid import uuid4

import httpx

from .common import headers, transaction

TRACE = ContextVar("shop_trace", default=None)
SOURCES = {
    "gateway": ("gateway-a", "checkout", "orders"),
    "orders": ("orders-a", "submit", "payments"),
    "payments": ("payments-a", "authorize", "payments"),
    "fulfilment": ("worker-a", "process", "orders"),
}
ENDPOINTS = {"/checkout": "gateway", "/orders": "orders", "/authorizations": "payments"}


def propagate(request):
    context = TRACE.get()
    if context:
        request.headers["X-Trace"], request.headers["X-Parent"] = context


def service_client(port):
    if port not in (8781,8782):
        raise ValueError("Unknown shop dependency")
    return httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False,
                        event_hooks={"request":[propagate]})


class Exporter:
    def __init__(self, service, credential, directory, *, limit=5000, client=None, jobs=None):
        self.service = service
        self.instance, self.operation, self.dependency = SOURCES[service]
        self.auth = headers(credential)
        self.client = client or httpx.Client(base_url="http://127.0.0.1:8770", timeout=1, trust_env=False)
        self.jobs = jobs
        self.queue = Queue(maxsize=limit)
        self.drop_file = directory/f"{service}.drops"
        self.drops = int(self.drop_file.read_text()) if self.drop_file.exists() else 0
        self.reported = 0
        self.previous = time.time()
        self.active = 0
        self.lock = Lock()
        self.stop = Event()
        self.threads = []

    def emit(self, kind, *, observed=None, **data):
        instant = datetime.now(timezone.utc) if observed is None else datetime.fromtimestamp(observed, timezone.utc)
        event = dict(id=str(uuid4()), at=instant.isoformat().replace("+00:00","Z"),
                     service=self.service, instance=self.instance, operation=self.operation, kind=kind, data=data)
        try:
            self.queue.put_nowait(event)
        except Full:
            with self.lock:
                self.drops += 1

    def metric(self, name, value, unit):
        self.emit("metric", name=name, value=value, unit=unit, interval_s=5)

    def sample(self):
        self.metric("heartbeat", 1, "count")
        if self.service == "payments":
            self.metric("pool_usage", min(1, self.active/16), "ratio")
        if self.jobs:
            with transaction(self.jobs, write=False) as db:
                now = time.time()
                depth, oldest = db.execute("SELECT COUNT(*),MIN(accepted_at) FROM orders WHERE status='accepted'").fetchone()
                accepted = db.execute("SELECT id,accepted_at FROM orders WHERE accepted_at>? AND accepted_at<=?",
                                      (self.previous,now)).fetchall()
                completed = db.execute("SELECT id,completed_at,completed_at-accepted_at AS delay FROM orders "
                                       "WHERE completed_at>? AND completed_at<=?", (self.previous,now)).fetchall()
            self.previous = now
            self.metric("queue_depth", depth, "jobs")
            self.metric("oldest_age", max(0,now-oldest) if depth else 0, "seconds")
            self.metric("arrivals", len(accepted), "jobs")
            self.metric("completions", len(completed), "jobs")
            self.metric("slots", 1, "workers")
            for row in accepted:
                self.emit("business", observed=row["accepted_at"], stage="accepted", result="ok",
                          transaction_ref=row["id"], elapsed_ms=0)
            for row in completed:
                self.emit("business", observed=row["completed_at"], stage="completed", result="ok", transaction_ref=row["id"],
                          elapsed_ms=max(0,row["delay"]*1000))

    def _sample_loop(self):
        while not self.stop.is_set():
            self.sample()
            self.stop.wait(5)

    def _send_loop(self):
        pending = []
        while not self.stop.is_set():
            if not pending:
                try:
                    pending.append(self.queue.get(timeout=.2))
                    while len(pending) < 100:
                        pending.append(self.queue.get_nowait())
                except Empty:
                    pass
            if self.reported != self.drops:
                self.reported = self.drops
                self.drop_file.write_text(str(self.reported))
                self.emit("log", level="warning", code="gap")
            if not pending:
                continue
            try:
                result = self.client.post("/v1/telemetry", headers=self.auth, json=dict(schema=1,events=pending))
                if result.status_code == 202:
                    pending.clear()
                    continue
                if result.status_code in (409,413,422):
                    with self.lock:
                        self.drops += len(pending)
                    pending.clear()
            except httpx.HTTPError:
                pass
            self.stop.wait(.25)
        outstanding = len(pending)+self.queue.qsize()
        if outstanding:
            self.drop_file.write_text(str(self.drops+outstanding))

    def start(self):
        self.emit("change", version="v1", resource="deployment")
        self.emit("log", level="info", code="started")
        for target in (self._send_loop, self._sample_loop):
            thread = Thread(target=target, daemon=True)
            self.threads.append(thread)
            thread.start()

    def close(self):
        self.stop.set()
        for thread in self.threads:
            thread.join(3)
        self.client.close()


def instrument(app, exporter):
    @app.middleware("http")
    async def observe(request, call_next):
        if ENDPOINTS.get(request.url.path) != exporter.service:
            return await call_next(request)
        trace, parent = request.headers.get("x-trace"), request.headers.get("x-parent")
        if exporter.service == "gateway" or not all(
                s and len(s)==32 and all(c in "0123456789abcdef" for c in s) for s in (trace,parent)):
            trace, parent = uuid4().hex, None
        span = uuid4().hex
        token = TRACE.set((trace, span))
        start, code = time.monotonic(), 500
        exporter.active += 1
        try:
            response = await call_next(request)
            code = response.status_code
            if exporter.service == "gateway":
                response.headers["X-Trace"] = trace
            return response
        finally:
            exporter.active -= 1
            TRACE.reset(token)
            ms = (time.monotonic()-start)*1000
            result = "ok" if code < 400 else "declined" if code == 402 else "timeout" if code == 504 else "error"
            exporter.emit("log", level="error" if code>=500 else "info", code="failed" if code>=400 else "succeeded")
            exporter.emit("span", trace_id=trace, span_id=span, parent_id=parent, duration_ms=ms,
                          dependency=exporter.dependency, result=result)
            if exporter.service == "gateway" and (code < 400 or code == 402 or code >= 500):
                exporter.emit("business", transaction_ref=trace, stage="checkout", result=result, elapsed_ms=ms)
    return app
