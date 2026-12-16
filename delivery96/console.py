"""Container entry point: fixed direct mode, no shop, lab or model calls."""

from pathlib import Path
import os

import uvicorn
from fastapi.responses import JSONResponse

from ops86.server import create_app
from .recovery import owner


def console(home,port):
    options = {}
    if os.environ.get("AIOPS_AUTH","local")!="local":
        if os.environ["AIOPS_AUTH"]!="keycloak":
            raise ValueError("Invalid authentication mode")
        options.update(keycloak=True,container=True)
    app = create_app(home,port,advisor="off",offline=True,**options)

    @app.get("/health/ready")
    def ready():
        m = app.state.monitor
        with m.lock:
            latest = m.host.samples[-1]["at"] if m.host.samples else None
            ok = latest is not None and 0<=m.clock()-latest<=10 and not m.stop.is_set()
        return JSONResponse(dict(ready=ok,authority=False),status_code=200 if ok else 503)

    return app


if __name__=="__main__":
    if not Path("/.dockerenv").is_file():
        raise SystemExit("Use python -m ops86.server outside Docker")
    port = int(os.environ.get("AIOPS_PORT","18960"))
    root = Path("/srv/artifacts")
    with owner(root):
        uvicorn.run(console(root/"live",port),host="0.0.0.0",port=port,
                    proxy_headers=False,access_log=False)
