from contextlib import contextmanager
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
from threading import Thread
from time import monotonic,sleep,time_ns
from uuid import uuid4

import httpx
import pytest
import uvicorn

from lab87.study import DOC,NAMESPACE
from ops86.server import create_app
from ops87.onboard import compile_documents


@contextmanager
def endpoint(handler):
    with ThreadingHTTPServer(("127.0.0.1",0),handler) as server:
        thread = Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(3)


def attributes(**data):
    return [dict(key=k,value=dict(stringValue=v)) for k,v in data.items()]


def resource(name,namespace=NAMESPACE):
    return dict(attributes=attributes(**{"service.namespace":namespace,"service.name":name,
                                         "service.version":"v1" if name=="storefront" else "v14.1"}))


def calls(client):
    """Record actual application call times and propagate the parent span."""
    spans = []
    class Service(BaseHTTPRequestHandler):
        def do_GET(self):
            start = time_ns()
            sid = uuid4().hex[:16]
            trace = self.headers.get("X-Trace") or uuid4().hex
            parent = self.headers.get("X-Parent")
            if parent:
                name,status = "catalog",503
            else:
                name = "storefront"
                status = client.get(child,headers={"X-Trace":trace,"X-Parent":sid}).status_code
            span = dict(traceId=trace,spanId=sid,name="GET",kind=2,startTimeUnixNano=str(start),
                        endTimeUnixNano=str(time_ns()),attributes=[
                            dict(key="http.response.status_code",value=dict(intValue=str(status)))])
            if parent:
                span["parentSpanId"] = parent
            spans.append(dict(resource=resource(name),scopeSpans=[dict(spans=[span])]))
            self.send_response(status)
            self.end_headers()

        def log_message(self,*args):
            pass
    with endpoint(Service) as child,endpoint(Service) as root:
        for _ in range(2):
            assert client.get(root).status_code==503
    return dict(resourceSpans=spans)


@pytest.fixture
def collector(tmp_path):
    path = os.getenv("AIOPS_OTELCOL")
    if not path:
        pytest.skip("Set AIOPS_OTELCOL to the pinned local Collector binary")
    if os.name=="nt":
        assert sha256(Path(path).read_bytes()).hexdigest()=="67a739a2a032fcff80ad77f4b8f9b4d32dc9ccd79bd4bd76fe56f967d8bfda0c"
    app = create_app(tmp_path,18920,collect=False)
    m = app.state.monitor
    m.register("catalog","Essai",None,compile_documents([DOC],NAMESPACE))
    server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=18920,access_log=False))
    thread = Thread(target=server.run,daemon=True)
    thread.start()
    env = dict(os.environ,AIOPS_APP_KEY="catalog",AIOPS_CONSOLE_PORT="18920")
    proc = subprocess.Popen([path,"--config=infra/otel.v92.yaml"],env=env)
    try:
        with httpx.Client(base_url="http://127.0.0.1:14318",timeout=6,trust_env=False) as client:
            deadline = monotonic()+12
            while monotonic()<deadline:
                if proc.poll() is not None:
                    pytest.fail("Collector stopped before startup")
                try:
                    if server.started and client.get("/v1/logs").status_code==405:
                        break
                except httpx.ConnectError:
                    pass
                sleep(.1)
            else:
                pytest.fail("Collector readiness timeout")
            yield client,m
    finally:
        proc.terminate()
        proc.wait(timeout=8)
        server.should_exit = True
        thread.join(8)


def test_three_real_collector_pipelines(collector):
    client,m = collector
    traces = calls(client)
    client.post("/v1/traces",json=traces).raise_for_status()
    point = dict(timeUnixNano=str(time_ns()),asDouble=.42)
    metric = dict(name="process.cpu.utilization",unit="1",gauge=dict(dataPoints=[point]))
    client.post("/v1/metrics",json=dict(resourceMetrics=[dict(resource=resource("catalog"),
                scopeMetrics=[dict(metrics=[metric])])])).raise_for_status()
    record = dict(timeUnixNano=str(time_ns()),body=dict(stringValue="INFO user private-value completed"))
    client.post("/v1/logs",json=dict(resourceLogs=[dict(resource=resource("catalog"),
                scopeLogs=[dict(logRecords=[record])])])).raise_for_status()
    app = m.apps["catalog"]
    assert len(app.samples)==6 and app.samples[-2]["cpu_ratio"]==.42
    assert m.logs[0]["message"]=="info user <*> completed"
    assert "private-value" not in json.dumps(m.snapshot())
    edge, = app.graph.snapshot(app.policy,m.clock())["links"]
    assert edge["status"]=="corroborated" and edge["count"]==2
    assert len(m.active)==2
    assert m.active["catalog","storefront"]["inquiry"]["agents"]["dependencies"]
    wrong = calls(client)
    wrong["resourceSpans"][0]["resource"]=resource("catalog","foreign")
    client.post("/v1/traces",json=wrong)
    assert len(app.samples)==6 and len(app.graph.spans)==4
