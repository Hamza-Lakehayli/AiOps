"""Foreground supervisor for the local V7 pilot; never stop processes by stored PID."""

import argparse
import asyncio
from contextlib import closing, contextmanager, ExitStack
import json
import multiprocessing
import os
import socket
import sqlite3
import threading
import time
from uuid import uuid4

import httpx
import uvicorn
from fastapi.responses import JSONResponse

from lab7 import client, other_client
from ops7 import profile, store
from shop import gateway, orders, payments, telemetry, worker

HOST = "127.0.0.1"
PORTS = {"platform":8770, "payments":8782, "orders":8781, "gateway":8780}


def http(port):
    return httpx.Client(base_url=f"http://{HOST}:{port}", timeout=2, trust_env=False)


def _disturb(app, name, origin):
    """Private T19 wall-clock harness only. No HTTP control or fault labels."""
    count = 0

    @app.middleware("http")
    async def simulate(request, call_next):
        nonlocal count
        minute = (time.monotonic()-origin.value)/60
        if name == "gateway" and request.url.path == "/checkout" and 16 <= minute < 19:
            count += 1
            if count % 8 == 0:
                return JSONResponse({"detail":"Unavailable"},status_code=503)
        if name == "payments" and request.url.path == "/authorizations" and 24 <= minute < 27:
            await asyncio.sleep(1.2)
        return await call_next(request)


def build(name, cfg, resources, origin=None):
    """Provision each factory with just the credentials needed at its boundary."""
    keys = cfg.registry()["credentials"]
    if name == "platform":
        from ops7.api import create_app
        return create_app(profile=cfg)
    if name == "payments":
        app = payments.create_app(path=cfg.home/"payments.sqlite", orders_digest=keys["orders"])
    elif name == "orders":
        app = orders.create_app(path=cfg.home/"orders.sqlite", gateway_digest=keys["gateway"],
                                observer_digest=keys["observer"], signing_key=cfg.credential("receipt-signing"),
                                payments=resources.enter_context(telemetry.service_client(8782)),
                                orders_key=cfg.credential("orders"))
    elif name == "gateway":
        app = gateway.create_app(customer_digest=keys["customer"], session_key=cfg.credential("session"),
                                 orders=resources.enter_context(telemetry.service_client(8781)),
                                 gateway_key=cfg.credential("gateway"))
    else:
        raise ValueError("Not an HTTP service")
    if origin is not None:
        _disturb(app, name, origin)
    exporter = telemetry.Exporter(name, cfg.credential("source-"+name), cfg.home)
    exporter.start()
    resources.callback(exporter.close)
    return telemetry.instrument(app, exporter)


def serve(name, cfg, stop, origin):
    if name == "runtime":
        from ops7.runtime import run_ticks
        from .workloads import study_path
        run_ticks(cfg,stop,study_path(os.getenv("OPS7_STUDY","pilot02")))
        return
    if name == "stream":
        from ops7.stream import run
        run(cfg, stop)
        return
    if name == "primary":
        path = cfg.home/"orders.sqlite"
        exporter = telemetry.Exporter("fulfilment", cfg.credential("source-fulfilment"), cfg.home, jobs=path)
        exporter.start()
        try:
            def service_time():
                return 2 if origin is not None and 32 <= (time.monotonic()-origin.value)/60 < 35 else .5
            worker.primary(path, stop, service_time)
        finally:
            exporter.close()
        return
    if name == "reports":
        with http(8770) as api:
            count = 0
            while not stop.is_set():
                events = other_client.render(count)
                while not stop.is_set():
                    try:
                        response = other_client.send(api, cfg.credential("source-reports"), events)
                        if response.status_code == 202:
                            break
                    except httpx.HTTPError:
                        pass
                    stop.wait(.5)
                count += 1
                stop.wait(1)
        return
    with ExitStack() as resources:
        app = build(name, cfg, resources, origin)
        server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORTS[name], access_log=False,
                                              log_level="warning", timeout_graceful_shutdown=4))
        def shutdown():
            stop.wait()
            server.should_exit = True
        threading.Thread(target=shutdown, daemon=True).start()
        server.run()


def status(cfg):
    states = {}
    for name, port in PORTS.items():
        with http(port) as service:
            try:
                response = service.get("/health/live")
                states[name] = response.status_code == 200 and response.json().get("live") is True
            except (httpx.HTTPError, ValueError):
                states[name] = False
    if states["platform"]:
        with http(8770) as api:
            response = api.get("/health/ready", headers=client.bearer(cfg.credential("viewer")))
            response.raise_for_status()
            states["platform_health"] = response.json()
    return states


def ensure_ports_free():
    for port in PORTS.values():
        with socket.socket() as sock:
            sock.bind((HOST,port))


def ensure_alive(children):
    failed = [p.name for p in children if p.exitcode is not None]
    if failed:
        raise RuntimeError(f"Unexpected service exit: {failed}")


def wait_ready(cfg, children, name):
    deadline = time.monotonic()+90
    with http(PORTS.get(name,8770)) as service:
        while time.monotonic()<deadline:
            ensure_alive(children)
            try:
                if name == "runtime":
                    result = service.get("/v1/services",headers=client.bearer(cfg.credential("viewer")))
                    snap = result.json().get("snapshot")
                    if snap and 0<=time.time()-snap["tick"]<10:
                        return
                elif name == "stream":
                    result = service.get("/health/ready", headers=client.bearer(cfg.credential("viewer")))
                    if result.json()["components"].get("stream") == "ready":
                        return
                elif service.get("/health/live").json()["live"]:
                    return
            except (httpx.HTTPError,KeyError,ValueError):
                pass
            time.sleep(.2)
    raise TimeoutError(f"Unavailable: {name}")


def request_stop(cfg):
    marker = cfg.home/"owner.json"
    if marker.exists():
        owner = json.loads(marker.read_bytes())
        (cfg.home/"stop").write_text(owner["run"], encoding="ascii")


@contextmanager
def running(cfg, *, soak_origin=None):
    profile.check(cfg)
    ensure_ports_free()
    ctx = multiprocessing.get_context("spawn")
    stop = ctx.Event()
    children = []
    run_id = uuid4().hex
    marker = cfg.home/"owner.json"
    cancel = cfg.home/"stop"
    with closing(sqlite3.connect(cfg.home/"supervisor.sqlite",timeout=.2)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        try:
            marker.write_text(json.dumps(dict(run=run_id)),encoding="ascii")
            names = ["platform","stream","payments","orders","primary","gateway","runtime"]
            if soak_origin is None:
                names.append("reports")
            for name in names:
                process = ctx.Process(target=serve, args=(name,cfg,stop,soak_origin), name="ops7-"+name, daemon=True)
                process.start()
                children.append(process)
                if name in PORTS or name in ("stream","runtime"):
                    wait_ready(cfg, children, name)

            def cancelled():
                ensure_alive(children)
                return cancel.exists() and cancel.read_text(encoding="ascii") == run_id

            yield cancelled
        finally:
            stop.set()
            deadline = time.monotonic()+12
            for process in reversed(children):
                process.join(max(0, deadline-time.monotonic()))
                if process.is_alive():
                    process.terminate()
                    process.join(3)
            marker.unlink(missing_ok=True)


def reconcile(journal, prefix):
    with closing(sqlite3.connect(journal)) as db:
        stages = dict(db.execute("SELECT stage,COUNT(*) FROM receipts WHERE request_key LIKE ? GROUP BY stage",
                                 (prefix+"%",)))
        jobs = db.execute("SELECT order_id,group_concat(stage) FROM (SELECT order_id,stage FROM receipts "
                          "WHERE request_key LIKE ? ORDER BY seq) GROUP BY order_id", (prefix+"%",)).fetchall()
        if any(history not in ("accepted","accepted,completed","declined") for _,history in jobs):
            raise RuntimeError("Invalid job history")
        attempts = db.execute("SELECT COUNT(*) FROM attempts WHERE request_key LIKE ?",(prefix+"%",)).fetchone()[0]
        return dict(attempts=attempts, accepted=stages.get("accepted",0), completed=stages.get("completed",0),
                    declined=stages.get("declined",0))


def projection(path, since, cutoff):
    with store.connect(path) as db:
        total, visible = db.execute("SELECT COUNT(*),COUNT(p.seq) FROM outbox o LEFT JOIN projection p "
                                    "ON o.seq=p.seq WHERE o.received BETWEEN ? AND ?", (since,cutoff)).fetchone()
        kinds = db.execute("SELECT DISTINCT o.service,json_extract(o.payload,'$.kind') FROM outbox o "
                           "JOIN projection p ON o.seq=p.seq WHERE o.received BETWEEN ? AND ?", (since,cutoff)).fetchall()
        stages = dict(db.execute("SELECT json_extract(o.payload,'$.data.stage'),COUNT(*) FROM outbox o "
                                 "JOIN projection p ON o.seq=p.seq WHERE o.received BETWEEN ? AND ? "
                                 "AND service='fulfilment' AND json_extract(o.payload,'$.kind')='business' "
                                 "GROUP BY 1", (since,cutoff)))
    return {"accepted_events":total, "projected":visible, "stages":stages,
            "shop_kinds":sorted({kind for svc,kind in kinds if svc!="reports"}),
            "report_kinds":sorted({kind for svc,kind in kinds if svc=="reports"})}


def smoke(cfg):
    prefix = uuid4().hex
    journal = cfg.home/"observer.sqlite"
    client.initialize(journal)
    since = time.time()
    with running(cfg) as cancelled, client.gateway_client() as gateway_http, http(8781) as merchant:
        session = client.login(gateway_http, cfg.credential("customer"))
        ids = {}
        for i in [*range(100),*range(10),100]:
            if cancelled():
                raise InterruptedError("Smoke interrupted")
            offer = client.Offer(time.time()+.06, f"{prefix}-{i}", "accept" if i<100 else "decline")
            code, order_id = client.drive(gateway_http, session, journal, offer)
            if i == 100:
                if code != 402:
                    raise RuntimeError("Missing business decline")
            elif code != 201 or ids.setdefault(i,order_id) != order_id:
                raise RuntimeError("Checkout or idempotency failure")
        if len(set(ids.values())) != 100:
            raise RuntimeError("Duplicate transaction")
        deadline = time.monotonic()+100
        while time.monotonic()<deadline and not cancelled():
            client.collect(merchant, cfg.credential("observer"), cfg.credential("receipt-signing"), journal)
            jobs = reconcile(journal, prefix)
            if jobs["completed"] == 100:
                if jobs != dict(attempts=111, accepted=100, completed=100, declined=1):
                    raise RuntimeError(f"Unreconciled jobs: {jobs}")
                if client.status(gateway_http, session, journal, ids[99]) != "completed":
                    raise RuntimeError("Receipt and customer status disagree")
                break
            time.sleep(.5)
        else:
            raise TimeoutError("Unfinished orders or cancelled run")
        # Use a fixed receipt cutoff: new heartbeats continue while the stream drains.
        path = cfg.home/"platform.sqlite"
        for _ in range(80):
            cutoff = time.time()
            if projection(path,since,cutoff)["stages"] == {"accepted":100,"completed":100}:
                break
            time.sleep(.2)
        else:
            raise RuntimeError("Missing or duplicate order telemetry")
        for _ in range(50):
            samples = projection(path, since, cutoff)
            missing = samples["accepted_events"]-samples["projected"]
            if not missing and len(samples["shop_kinds"]) == len(samples["report_kinds"]) == 5:
                return dict(**jobs, **samples, unaccounted_at_cutoff=missing)
            time.sleep(.2)
        raise RuntimeError(f"Incomplete projection: {samples}, missing={missing}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["up","status","smoke","down"])
    command = parser.parse_args().command
    cfg = profile.load_profile()
    if command == "up":
        with running(cfg) as cancelled:
            print(json.dumps(status(cfg)), flush=True)
            while not cancelled():
                time.sleep(.5)
    elif command == "down":
        request_stop(cfg)
    else:
        print(json.dumps(smoke(cfg) if command=="smoke" else status(cfg)))


if __name__ == "__main__":
    main()
