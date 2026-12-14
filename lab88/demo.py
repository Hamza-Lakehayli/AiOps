"""Temporary V8.8 console: attributed, contradicted and ambiguous synthetic incidents."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from lab87.demo import workspace as catalog_workspace
from lab87.study import DOC
from ops87.onboard import compile_documents


def workspace(home,port,advisor="off",*,collect=True):
    app = catalog_workspace(home,port,advisor,collect=collect)
    monitor = app.state.monitor
    namespace = "studio/lab/operations/processing"
    policy = compile_documents([DOC.with_name("processing.md")],namespace)
    monitor.register("processing","Démo synthétique · Traitements",None,policy)
    item = monitor.apps["processing"]
    for service,ratio in (("facturation",.34),("livraison",.97)):
        for i in range(2):
            monitor.ingest(item,dict(namespace=namespace,id=str(i),service=service,version="v2",
                               at=monitor.clock(),cpu_ratio=ratio,db_used=24,db_wait_ms=1410+130*i,
                               code="ACQUISITION_TIMEOUT",exclude=["synthetic"]))
    return app


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8791)
    parser.add_argument("--advisor",choices=["off","nvidia","local"],default="off")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        print(f"Démo synthétique : http://127.0.0.1:{args.port}/#incidents",flush=True)
        uvicorn.run(workspace(Path(directory),args.port,args.advisor),host="127.0.0.1",port=args.port,access_log=False)
