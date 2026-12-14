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


def workspace(home, port, advisor="off", *, collect=True):
    app = create_app(home, port, advisor=advisor,collect=collect)
    monitor = app.state.monitor
    policy = compile_documents([DOC],NAMESPACE)
    monitor.register("catalog","Démo synthétique · Catalogue",None,policy)
    item = monitor.apps["catalog"]
    # Isolated historical projections, never observations for healthy learning.
    for age,final in ((90,80),(30,455)):
        start = monitor.clock()-age
        points = [dict(at=start+i*2,duration_ms=125+20*i) for i in range(6)]
        stream = [("catalog","catalog",points,"duration_ms",300)]
        monitor.forecasts.update(stream,start+10)
        points.append(dict(at=start+12,duration_ms=final))
        monitor.forecasts.update(stream,start+12)
        if final<300:
            points.extend(dict(at=start+i,duration_ms=final) for i in (14,16))
            monitor.forecasts.update(stream,start+16)
    now = time_ns()
    for end in (now-1_000_000_000,now):
        for event,span,wait in normalize(policy,"traces",example(end),monitor.clock()):
            monitor.ingest(item,dict(event,exclude=["synthetic"]),span=span,lock_wait=wait)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8791)
    parser.add_argument("--advisor",choices=["off","nvidia","local"],default="off")
    args = parser.parse_args()
    port = args.port
    with TemporaryDirectory() as directory:
        print(f"Démo synthétique : http://127.0.0.1:{port}/#map/catalog",flush=True)
        uvicorn.run(workspace(Path(directory),port,args.advisor),host="127.0.0.1",port=port,access_log=False)
