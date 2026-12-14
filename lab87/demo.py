"""Temporary live console for a disclosed synthetic OTLP trace example."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time_ns
from uuid import uuid4

import uvicorn

from ops86.server import create_app
from ops87.onboard import compile_documents
from ops87.otel import normalize
from .study import DOC, NAMESPACE


def example(end):
    """Two declared services plus an observed inventory hop not listed in the docs."""
    trace = uuid4().hex
    parent = ""
    resources = []
    for service, release, ms in (("storefront","v1",520), ("catalog","v14.1",455), ("inventory","v17",12)):
        attrs = [{"key":"http.response.status_code","value":{"intValue":"200"}}]
        if service == "catalog":
            attrs.append(dict(key="aiops.db.lock_wait_ms",value=dict(doubleValue=245.)))
        span = dict(name="demo", traceId=trace, spanId=uuid4().hex[:16], parentSpanId=parent,
                    startTimeUnixNano=str(end-int(ms*1e6)),endTimeUnixNano=str(end),attributes=attrs)
        identifiers = {"service.namespace":NAMESPACE,"service.name":service,"service.version":release}
        res = dict(attributes=[dict(key=k,value=dict(stringValue=v)) for k,v in identifiers.items()])
        resources.append(dict(resource=res,scopeSpans=[dict(spans=[span])]))
        parent = span["spanId"]
        end -= 1_000_000
    return dict(resourceSpans=resources)


def workspace(home, port):
    app = create_app(home, port)
    monitor = app.state.monitor
    policy = compile_documents([DOC],NAMESPACE)
    monitor.register("catalog","Démo synthétique · Catalogue",None,policy)
    item = monitor.apps["catalog"]
    now = time_ns()
    for end in (now-1_000_000_000,now):
        for event,span,wait in normalize(policy,"traces",example(end),monitor.clock()):
            monitor.ingest(item,dict(event,exclude=["synthetic"]),span=span,lock_wait=wait)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8791)
    port = parser.parse_args().port
    with TemporaryDirectory() as directory:
        print(f"Démo synthétique : http://127.0.0.1:{port}/#map/catalog",flush=True)
        uvicorn.run(workspace(Path(directory),port),host="127.0.0.1",port=port,access_log=False)
