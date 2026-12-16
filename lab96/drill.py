"""Disposable packaging drill. Never connect to the operator workspace."""

from base64 import b64encode
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic,time
from uuid import uuid4

import httpx
from playwright.sync_api import expect,sync_playwright


ROOT = Path(__file__).resolve().parents[1]
BASE = "72397652a942b926e2a9dfb029cb9bb46e14da97"
IMAGE = "aiops-console:9.6.1"
URL = "http://127.0.0.1:18960"


def previous(tag):
    """Package the actual previous app with today's container bootstrap and dependencies."""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("infra/Dockerfile.v96","infra/Dockerfile.v96.dockerignore",
                     "delivery96/console.py","delivery96/recovery.py","delivery96/dependencies.py","requirements.txt"):
            path = root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/name,path)
        launcher = root/"delivery96/console.py"
        launcher.write_text(launcher.read_text(encoding="utf8").replace(',offline=True',''),encoding="utf8")
        names = subprocess.check_output(["git","ls-tree","-r","--name-only",BASE],text=True).splitlines()
        allowed = [n for n in names if n.startswith(("ops","lab7/","lab82/","lab812/"))
                   and (n.endswith(".py") or n.startswith("ops86/static/"))
                   or n in ("docs/evidence/v9-reserve01.json","docs/evidence/v9-audit.json")]
        archive = root/"old.zip"
        subprocess.run(["git","archive","--format=zip","-o",str(archive),BASE,"--",*allowed],check=True)
        shutil.unpack_archive(archive,root)
        subprocess.run(["docker","build","-q","--build-arg","RELEASE=9.5.2","-f","infra/Dockerfile.v96",
                        "-t",tag,"."],cwd=root,check=True,timeout=300)


@contextmanager
def fixture():
    project = "drill96-"+uuid4().hex[:12]
    old = project+":9.5.2"
    def compose(*args,image=IMAGE,slot="primary",check=True):
        return subprocess.run(["docker","compose","-p",project,"-f",str(ROOT/"infra/compose.v96.yml"),*args],
            env=dict(os.environ,AIOPS_SLOT=slot,AIOPS_IMAGE=image,AIOPS_PORT="18960"),
            capture_output=True,text=True,timeout=120,check=check)
    if compose("ps","-aq").stdout.strip():
        raise RuntimeError("Nonempty project")
    previous(old)
    try:
        yield compose,old
    except Exception:
        print(compose("logs","--tail","12","console",check=False).stdout)
        raise
    finally:
        compose("--profile","maintenance","down","--volumes","--timeout","12")
        subprocess.run(["docker","image","rm",old],check=True)


def setup(client):
    guide = b64encode(b"Service routing v3\nRequest timeout: 500 ms\n").decode()
    config = dict(key="trial",name="Essai",namespace="demo/lab/web/trial",documents={"rules.md":guide})
    client.post("/api/apps",json=config).raise_for_status()
    client.post("/api/drafts",json=dict(config,key="pending",namespace="demo/lab/web/pending")).raise_for_status()
    for i in range(2):
        client.post("/api/apps/trial/events",json=dict(namespace=config["namespace"],id=str(i),
                    at=time(),service="routing",version="v3",duration_ms=750)).raise_for_status()
    return facts(client)


def facts(client):
    live = client.get("/api/live").raise_for_status().json()
    assert live["authority"] is False and live["transport"]=="direct"
    assert any(d["key"]=="pending" for d in live["drafts"])
    case, = client.get("/api/apps/trial/history").raise_for_status().json()["cases"]
    assert not case["authority"] and case["reason"]=="timeout"
    revision = client.get("/api/apps/trial/learning").raise_for_status().json()["revision"]
    return case,revision


def browser():
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome",headless=True)
        page = chrome.new_page()
        errors = []
        page.on("pageerror",lambda exc:errors.append(type(exc).__name__))
        page.goto(URL+"/#incidents")
        expect(page.locator("footer")).to_contain_text("V9.6.1")
        page.get_by_role("button",name="Délai dépassé · routing").click()
        expect(page.get_by_text("À la confirmation",exact=True).first).to_be_visible()
        page.goto(URL+"/#apps")
        page.get_by_role("button",name="Reprendre",exact=True).click()
        expect(page.get_by_role("dialog")).to_contain_text("Reprendre le brouillon")
        assert not errors,errors
        chrome.close()


def run():
    up = ("up","-d","--no-build","--wait","console")
    maintenance = ("run","--rm","-T","maintenance")
    with fixture() as (compose,old),httpx.Client(base_url=URL,headers={"X-AiOps":"live"},
                                                 timeout=8,trust_env=False) as client:
        compose(*up,image=old)
        assert "V9.5.2" in client.get("/").text
        before = setup(client)
        compose("stop","console")
        compose(*maintenance,"backup","before")
        start = monotonic()
        compose(*up)
        duration = monotonic()-start
        assert facts(client)==before
        assert client.get("/api/live").json()["offline"]
        assert client.get("/metrics").status_code==200
        assert client.get("/api/live",headers={"Host":"outside.invalid"}).status_code==403
        assert compose(*maintenance,"backup","busy",check=False).returncode!=0
        browser()
        compose("stop","console")
        start = monotonic()
        compose(*maintenance,"restore","before",slot="recovery")
        compose(*up,image=old,slot="recovery")
        assert "V9.5.2" in client.get("/").text and facts(client)==before
        print(json.dumps(dict(upgrade_s=round(duration,2),rollback_s=round(monotonic()-start,2),
                              restored=True,browser=True,authority=False)))


if __name__=="__main__":
    run()
