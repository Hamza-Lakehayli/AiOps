"""Loopback-only storage fixtures, private project name and fresh data per run."""

from contextlib import contextmanager
import os
from secrets import token_hex
import subprocess
from time import monotonic,sleep

import httpx

from ops7.profile import ROOT


COMPOSE = ROOT/"infra/compose.v93.yml"
TEMPO = ROOT/"infra/tempo.v93.yaml"
LOKI = "http://127.0.0.1:49310"
TRACING = {
    "tempo":{"alpha":(49318,49320),"beta":(49318,49320)},
    "jaeger":{"alpha":(49319,49386),"beta":(49321,49387)}
}


def wait(check,deadline):
    while monotonic()<deadline:
        try:
            if check():
                return True
        except httpx.TransportError:
            pass
        sleep(.2)
    return False


@contextmanager
def cluster():
    project = "storage93-"+token_hex(6)
    secret = token_hex(24)
    def compose(*args):
        return subprocess.run(["docker","compose","-p",project,"-f",str(COMPOSE),*args],
                              env=dict(os.environ,STORAGE93_PASSWORD=secret),timeout=150,
                              check=True,text=True,capture_output=True).stdout.strip()

    if compose("ps","-aq"):
        raise RuntimeError("Project already exists")
    try:
        deadline = monotonic()+90
        compose("up","-d","--wait","--wait-timeout","90")
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=3) as client:
            for port,path in ((49310,"/ready"),(49320,"/ready"),(49386,"/api/services"),(49387,"/api/services")):
                if not wait(lambda:client.get(f"http://127.0.0.1:{port}{path}").status_code==200,deadline):
                    raise RuntimeError(f"Fixture not ready on {port}")
            yield client,secret,compose
    finally:
        compose("down","--volumes","--timeout","10")
