"""Disposable private shop projects. No host endpoints, profiles or build context."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
from secrets import choice,token_hex
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
import time

import httpx
import uvicorn

from shop import gateway,orders,payments,worker
from shop.common import headers
from .witness import receipt,schedule

ROOT = Path(__file__).resolve().parents[1]
STORE = Path("/store/orders.sqlite")


def serve(role):
    env = os.environ
    if role=="worker":
        if env.get("RENDER_MODE","ordinary")!="ordinary":
            from .renderer import run
            run(STORE,env["RENDER_MODE"])
            return
        worker.primary(STORE,Event())
        return
    if role=="observer":
        Event().wait()
        return
    if role=="payments":
        app = payments.create_app(path=Path("/tmp/payments.sqlite"),orders_digest=env["ORDERS_DIGEST"])
    elif role=="orders":
        app = orders.create_app(path=STORE,gateway_digest=env["GATEWAY_DIGEST"],
                                observer_digest=env["OBSERVER_DIGEST"],signing_key=env["SIGNING"],
                                payments=httpx.Client(base_url="http://payments:8000",trust_env=False),orders_key=env["ORDERS"])
    else:
        app = gateway.create_app(customer_digest=env["CUSTOMER_DIGEST"],session_key=env["SESSION"],
                                 orders=httpx.Client(base_url="http://orders:8000",trust_env=False),gateway_key=env["GATEWAY"])
    uvicorn.run(app,host="0.0.0.0",port=8000,access_log=False)


def purchases():
    with httpx.Client(base_url="http://gateway:8000",trust_env=False,timeout=12) as client:
        session = client.post("/session",headers=headers(os.environ["CUSTOMER"])).raise_for_status().json()
        jobs = schedule(4100,range(20))
        results = []
        for job in (*jobs,jobs[0]):
            result = client.post("/checkout",headers=headers(session["session"]),json=job.body())
            results.append(result.raise_for_status().json()["order_id"])
        if len(set(results))!=20 or results[-1]!=results[0]:
            raise RuntimeError("Purchase mismatch")
        for _ in range(120):
            records = client.get("http://orders:8000/internal/receipts",
                                 headers=headers(os.environ["OBSERVER"])).raise_for_status().json()
            if len(records)>=40:
                print(json.dumps(dict(ids=results[:-1],receipts=records)))
                return
            time.sleep(.5)
        raise RuntimeError("No complete receipts")


def command(args,cwd,env=None,timeout=150):
    result = subprocess.run(args,cwd=cwd,env=env,timeout=timeout,capture_output=True,text=True,encoding="utf8",
                            errors="replace")
    if result.returncode:
        if args[1]=="build":
            raise RuntimeError("Source-only image build failed: "+result.stderr[-900:])
        if args[-1]=="purchase":
            lines = result.stderr.splitlines()
            raise RuntimeError("Observer failed: "+(lines[-1][:220] if lines else "no response"))
        # Never include configuration, Compose output or credentials in errors.
        raise RuntimeError(f"Trial command {args[1]} failed ({result.returncode})")
    return result.stdout.strip()


def build_context(tmp):
    for name in ("requirements.txt","infra/Dockerfile.thesis","infra/compose.thesis.yml",
                 "shop/common.py","shop/payments.py","shop/orders.py","shop/gateway.py","shop/worker.py",
                 "lab_thesis/stack.py","lab_thesis/witness.py","lab_thesis/renderer.py","lab_thesis/workload.py"):
        dest = tmp/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/name,dest)


class Arm:
    def __init__(self,tmp,image):
        self.tmp = tmp
        self.name = "thesis-"+token_hex(10)
        keys = {k:token_hex(32) for k in ("CUSTOMER","GATEWAY","ORDERS","OBSERVER","SESSION","SIGNING")}
        digests = {k+"_DIGEST":sha256(v.encode()).hexdigest() for k,v in keys.items()}
        self.env = dict(os.environ,**keys,**digests,TRIAL_IMAGE=image)

    def compose(self,*args):
        return command(["docker","compose","-p",self.name,"-f","infra/compose.thesis.yml",*args],self.tmp,self.env)

    def inspect(self):
        uid = self.compose("ps","-aq","worker")
        data, = json.loads(command(["docker","inspect",uid],self.tmp))
        cfg,state = data["HostConfig"],data["State"]
        if (cfg["Memory"]!=256*2**20 or cfg["MemorySwap"]!=cfg["Memory"] or cfg["NanoCpus"]!=10**9
                or not state["Running"] or data["RestartCount"] or cfg["PortBindings"]
                or cfg["RestartPolicy"]["Name"] not in ("no","") or "size=64m" not in cfg["Tmpfs"]["/scratch"]
                or any(m["Type"]=="bind" for m in data["Mounts"])):
            raise RuntimeError("Unverified worker isolation")
        store, = [m["Name"] for m in data["Mounts"] if m["Destination"]=="/store"]
        if store!=self.name+"_orders":
            raise RuntimeError("Unverified store")
        return uid,state["Pid"],state["StartedAt"]

    def ready(self):
        self.compose("up","-d","--wait","--wait-timeout","80")
        internal = command(["docker","network","inspect",self.name+"_default","--format","{{.Internal}}"],self.tmp)
        if internal!="true" or len(self.compose("ps","-q").split())!=5:
            raise RuntimeError("Unverified trial network")
        limits = self.compose("exec","-T","worker","python","-B","-c",
            "import os; s=os.statvfs('/scratch'); print(open('/sys/fs/cgroup/memory.max').read().strip(),s.f_blocks*s.f_frsize)")
        if limits!=f"{256*2**20} {64*2**20}":
            raise RuntimeError("No verified cgroup or scratch limit")
        self.identity = self.inspect()
        if not self.identity[1]:
            raise RuntimeError("Missing initial PID")

    def smoke(self):
        data = json.loads(self.compose("exec","-T","observer","python","-B","-m","lab_thesis.stack","purchase"))
        rows = [receipt(record,self.env["SIGNING"]) for record in data["receipts"]]
        expected = {j.key:uid for j,uid in zip(schedule(4100,range(20)),data["ids"],strict=True)}
        if len(rows)!=40 or self.inspect()!=self.identity:
            raise RuntimeError("Worker or ledger changed")
        for stage in ("accepted","completed"):
            if {r["request_key"]:r["order_id"] for r in rows if r["stage"]==stage}!=expected:
                raise RuntimeError("Receipt mismatch")
        return len(expected)


@contextmanager
def pair(mode="ordinary"):
    if mode not in ("ordinary","memory","scratch","queue","healthy"):
        raise ValueError("Unknown rendering mode")
    if command(["docker","info","--format","{{.OSType}}"],ROOT,timeout=60)!="linux":
        raise RuntimeError("Linux engine required")
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        build_context(tmp)
        image = "aiops-thesis-"+token_hex(10)
        arms = [Arm(tmp,image) for _ in range(2)]
        owned = []
        command(["docker","build","-f","infra/Dockerfile.thesis","-t",image,"."],tmp,timeout=300)
        try:
            for arm in arms:
                arm.env.update(RENDER_MODE=mode,TRIAL_TOKEN=token_hex(32),TRIAL_SCOPE=arm.name)
                if arm.compose("ps","-aq"):
                    raise RuntimeError("Project collision")
                owned.append(arm)
                arm.ready()
            treatment = choice((0,1))
            if arms[0].identity==arms[1].identity:
                raise RuntimeError("Shared worker identity")
            yield arms,treatment
        finally:
            for arm in owned:
                arm.compose("down","--volumes","--timeout","5")
                if arm.compose("ps","-aq"):
                    raise RuntimeError("Trial services remain")
            command(["docker","image","rm",image],tmp)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke",action="store_true")
    parser.add_argument("role",nargs="?",choices=["gateway","orders","payments","worker","observer","purchase"])
    args = parser.parse_args()
    if args.smoke:
        with pair() as (arms,treatment):
            print("Witness assignment:",treatment,"worker PIDs:",[arm.identity[1] for arm in arms])
            totals = [arm.smoke() for arm in arms]
        print("Signed completions",totals,"cleanup verified")
    elif args.role=="purchase":
        purchases()
    elif args.role:
        serve(args.role)
    else:
        parser.error("Specify --smoke")
