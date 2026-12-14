"""Temporary operator journey fixture. No live collection, inference or shop."""

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

import uvicorn

from lab88.demo import workspace
from ops8 import nvidia
from ops86 import impact, investigate
from ops86.monitor import http_policy


def fixture(home,port):
    app = workspace(home,port,advisor="off",collect=False)
    monitor = app.state.monitor
    start = time.time()
    for i in range(12):
        for j,value in enumerate([91,94,95,60,50,40]):
            now = start-500+i*30+j*2
            monitor.clock = lambda:now
            monitor.detect("host","cpu",value>=90,"CPU ≥ 90 %",
                           dict(at=now,observed=value,threshold=90),{},3)
    monitor.clock = time.time
    monitor.register("transient","Dossier temporaire","http://127.0.0.1:18792/",http_policy("transient",500))
    for bad in (True,True,False,False,False):
        monitor.detect("transient","http",bad,"HTTP 503" if bad else None,
                       dict(at=time.time(),trigger="fixture",latest_fields={"status":503 if bad else 200}),{})
    snapshot = monitor.snapshot
    last = -1
    def live():
        nonlocal last
        with monitor.lock:
            tick = int((time.time()-start)//2)
            if tick!=last:
                last = tick
                now = monitor.clock()
                # A sliding synthetic gauge for the simultaneous-risk UI check.
                monitor.host.samples.clear()
                monitor.host.samples.extend(dict(at=now-22+2*i,cpu=45+3*i) for i in range(12))
                monitor.update_predictions()
                if tick>=15 and "transient" in monitor.apps:
                    monitor.remove("transient")
                phase = tick%20
                bad = phase<6
                monitor.detect("aiops","http",bad,"HTTP 503" if bad else None,
                               dict(at=now,trigger=str(tick),latest_fields={"status":503 if bad else 200}),{})
            return snapshot()
    monitor.snapshot = live
    return app


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=18792)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        # In this fixture process only: exercise missing key and rejection offline.
        os.environ.pop("NVIDIA_API_KEY",None)
        nvidia.ENV_FILE = home/".env"
        def reject(messages):
            time.sleep(1)
            return "{}"
        investigate.advisor.local = impact.local_impact = reject
        uvicorn.run(fixture(home,args.port),host="127.0.0.1",port=args.port,access_log=False)
