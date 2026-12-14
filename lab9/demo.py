"""Launch the isolated V9 queue sandbox; there is no operational target."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from ops86.server import create_app
from .sandbox import Sandbox


def workspace(home,port=8793,collect=True):
    return create_app(home,port,collect=collect,sandbox=Sandbox())


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8793)
    port = parser.parse_args().port
    with TemporaryDirectory() as tmp:
        print(f"Laboratoire isolé : http://127.0.0.1:{port}/#prevention",flush=True)
        uvicorn.run(workspace(Path(tmp),port),host="127.0.0.1",port=port,access_log=False)
