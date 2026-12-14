"""Run a new isolated project; no host port publishing, data mounts or existing services."""

import json
from pathlib import Path
import subprocess
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ROOT/"infra/compose.v86.yml"
SERVICES = ("db", "redis", "worker", "vote", "result", "cache")


def command(args, timeout=120):
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf8",
                            errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"Lab command failed ({result.returncode}): {result.stderr[-1500:]}")
    return result.stdout


def exercise(smoke=False):
    project = "aiops86-"+uuid4().hex[:16]
    compose = ["docker", "compose", "--project-name", project, "--file", str(COMPOSE)]
    if command(compose+["ps", "-aq"]).strip():
        raise RuntimeError("Existing project refused")
    print("Isolated project:", project, flush=True)
    try:
        command(compose+["build", "probe"], timeout=240)
        command(compose+["up", "-d", "--wait", "--wait-timeout", "80", *SERVICES], timeout=240)
        internal = command(["docker", "network", "inspect", project+"_default", "--format", "{{.Internal}}"])
        if internal.strip() != "true":
            raise RuntimeError("External network refused")
        ids = command(compose+["ps", "-q"]).split()
        if len(ids) != len(SERVICES):
            raise RuntimeError("Incomplete lab")
        for uid in ids:
            ports = command(["docker", "inspect", "--format", "{{json .HostConfig.PortBindings}}", uid])
            if json.loads(ports):
                raise RuntimeError("Host port publishing refused")
        run = compose+["run", "--no-deps", "--rm", "-T", "-e", "V86_ISOLATED=yes"]
        if smoke:
            run += ["-e", "V86_SMOKE=yes"]
        raw = command(run+["probe"], timeout=90 if smoke else 1350)
        log = [json.loads(line) for line in raw.splitlines() if line.strip()]
        if not log or log[0]["kind"] != "ready" or log[0]["versions"]["external_route"]:
            raise RuntimeError("Unverified isolation")
        if smoke and log[-1] != dict(kind="smoke", reconciled=1):
            raise RuntimeError("Probe failed")
        return log
    finally:
        command(compose+["down", "--volumes", "--rmi", "local", "--timeout", "5"], timeout=120)


if __name__ == "__main__":
    print(exercise(smoke=True))
