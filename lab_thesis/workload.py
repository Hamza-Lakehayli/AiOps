"""Live pairs on an aligned clock. The client continues submitting after a worker exit."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import httpx
from shop.common import canonical,headers,transaction
from .stack import STORE,command,pair
from .witness import Run,inspect_arm,receipt,schedule
from .renderer import PAGES


def expected(job,count):
    digest = sha256()
    for index in range(count):
        text = canonical({"page":index,"order":job.body()})+b"\n"
        whole,remainder = divmod(65536,len(text))
        digest.update(text*whole+text[:remainder])
    return digest.hexdigest()


def checkout(http,auth,job,start):
    """One bounded retry with the identical order key; keep first-attempt errors visible."""
    sent = time.monotonic()-start
    codes = []
    for attempt in range(2):
        try:
            response = http.post("/checkout",json=job.body(),headers=auth)
            code = response.status_code
            uid = response.json()["order_id"] if code==201 else None
        except httpx.HTTPError:
            code,uid = 0,None
        codes.append(code)
        if code not in (0,503,504) or attempt:
            break
        time.sleep(.1)
    return dict(key=job.key,digest=job.digest(),sent=sent,at=time.monotonic()-start,
                status=code,order_id=uid,attempt_status=codes)


def client():
    """Runs in the observer, separated from the store and worker."""
    with httpx.Client(base_url="http://gateway:8000",trust_env=False,timeout=4) as http:
        session = http.post("/session",headers=headers(os.environ["CUSTOMER"])).raise_for_status().json()
        auth = headers(session["session"])
        print("ready",flush=True)
        config = json.loads(input())
        origin = config["origin"]
        start = time.monotonic()+origin-time.time()
        # A slow response must not shift the following scheduled offers.
        with ThreadPoolExecutor(8) as pool:
            pending = []
            for job in schedule(config["seed"],config["times"]):
                time.sleep(max(0,start+job.at-time.monotonic()))
                pending.append(pool.submit(checkout,http,auth,job,start))
            for future in pending:
                print(json.dumps(future.result()),flush=True)
        input()
        after = 0
        while True:
            rows = http.get("http://orders:8000/internal/receipts",params={"after":after},
                            headers=headers(os.environ["OBSERVER"])).raise_for_status().json()
            if not rows:
                break
            print(json.dumps(rows),flush=True)
            after = rows[-1]["receipt"]["seq"]


def observer():
    """Observe worker counters and independently query orders, outside worker limits."""
    print("ready",flush=True)
    for text in sys.stdin:
        message = json.loads(text)
        if isinstance(message,dict) and set(message)=={"request","tag"}:
            tmp = STORE.with_suffix(".writing")
            tmp.write_bytes(canonical(message))
            tmp.replace(STORE.with_suffix(".mailbox"))
            print("queued",flush=True)
            continue
        with transaction(STORE,write=False) as db:
            if message=="reports":
                reports = db.execute("SELECT request_key,r.digest,r.preview,r.pages FROM reports r JOIN orders o ON o.id=r.id").fetchall()
                print(json.dumps([list(r) for r in reports]),flush=True)
                break
            row = db.execute("""SELECT count(*),sum(status='completed'),min(CASE WHEN status='accepted' THEN accepted_at END)
                              FROM orders WHERE status IN ('accepted','completed')""").fetchone()
            latest = db.execute("""SELECT o.request_key,r.digest,r.preview,r.pages,c.at
                FROM receipts c JOIN orders o ON o.id=c.order_id JOIN reports r ON r.id=o.id
                WHERE c.stage='completed' ORDER BY c.seq DESC LIMIT 1""").fetchone()
        signal = json.loads(STORE.with_suffix(".json").read_text())
        print(json.dumps(dict(signal,accepted=row[0],completed=row[1] or 0,accepted_orders=row[0],queue_at=time.time(),
                              latest=list(latest) if latest else None,
                              oldest=0 if row[2] is None else time.time()-row[2])),flush=True)


def connect(arm,role,task):
    uid = arm.compose("ps","-q",role)
    proc = subprocess.Popen(["docker","exec","-i",uid,"python","-u","-B","-m","lab_thesis.workload",task],
                            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8")
    if proc.stdout.readline().strip()!="ready":
        raise RuntimeError("Trial client not ready")
    return proc


def send(proc,value):
    proc.stdin.write(json.dumps(value)+"\n")
    proc.stdin.flush()


def close_channel(proc):
    # Do not leave an observer waiting for the final receipt request after
    # a cancelled experiment. Only the launcher owns these pipes.
    try:
        proc.stdin.close()
    except BrokenPipeError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.terminate()
        proc.wait(timeout=5)


def collect(proc,n):
    responses = [json.loads(proc.stdout.readline()) for _ in range(n)]
    receipts = []
    for line in proc.stdout:
        receipts.extend(json.loads(line))
    return responses,receipts


def state(arm):
    uid,pid,started = arm.identity
    # Read only external process metadata, never the container environment.
    raw = command(["docker","inspect","--format","{{.RestartCount}} {{json .State}}",uid],arm.tmp)
    restarts,body = raw.split(" ",1)
    result = json.loads(body)
    if int(restarts) or result["StartedAt"]!=started or result["Running"] and result["Pid"]!=pid:
        raise RuntimeError("Process replaced")
    if result["Running"]:
        return None
    logs = arm.compose("logs","--tail","24","worker")
    category = next((name for text,name in (("database is locked","store_busy"),("Lost worker claim","claim_lost"),
                    ("Incomplete worker receipt","claim_expired"),("IntegrityError","store_integrity"),
                    ("[Errno 28]","capacity"),("MemoryError","allocation")) if text in logs),"unknown")
    return dict(exit_code=result["ExitCode"],oom=result["OOMKilled"],
                error_category=category,
                enospc="[Errno 28]" in logs and "renderer.py" in logs,
                finished=datetime.fromisoformat(result["FinishedAt"]).timestamp())


def measure(arms,seed,times,duration,callback=None):
    """Two identical, independently submitted tapes. No planned outcome enters the apps."""
    if not times or not 0<=times[0]<=times[-1]<duration<=240 or len(times)>1000:
        raise ValueError("Unbounded experiment")
    with ThreadPoolExecutor(2) as pool, ExitStack() as channels:
        def channel(arm,role,task):
            proc = connect(arm,role,task)
            channels.callback(close_channel,proc)
            return proc
        clients = [channel(a,"observer","client") for a in arms]
        readers = [channel(a,"orders","observer") for a in arms]
        return _measure(arms,seed,times,duration,callback,pool,clients,readers)


def _measure(arms,seed,times,duration,callback,pool,clients,readers):
    origin = time.time()+2
    run = Run(schedule(seed,times),origin=time.monotonic()+2)
    for proc in clients:
        send(proc,dict(seed=seed,times=times,origin=origin))
    frames = [[],[]]
    with ExitStack() as deadline:
        from threading import Timer
        watchdog = Timer(248,lambda:[p.terminate() for p in clients+readers if p.poll() is None])
        watchdog.start()
        deadline.callback(watchdog.cancel)
        futures = [pool.submit(collect,p,len(times)) for p in clients]
        for t in range(0,duration+1):
            time.sleep(max(0,t-run.elapsed()))
            if run.elapsed()>240:
                raise TimeoutError("Trial duration exceeded")
            if t%2 and t%5:
                continue
            for proc in readers:
                send(proc,"sample")
            for i,proc in enumerate(readers):
                frame = json.loads(proc.stdout.readline())
                frame.update(measured=frame["at"]-origin,queue_at=frame["queue_at"]-origin,elapsed=run.elapsed())
                frames[i].append(frame)
                if callback:
                    callback(run,i,arms[i],t,frame,proc)
        for proc in clients:
            send(proc,"finish")
        for proc in readers:
            send(proc,"reports")
        results = []
        for i,arm in enumerate(arms):
            reports = json.loads(readers[i].stdout.readline())
            responses,receipts = futures[i].result(timeout=20)
            for record in receipts:
                receipt(record,arm.env["SIGNING"])
            outputs = {}
            by_key = {job.key:job for job in run.offers}
            for key,digest,preview,count in reports:
                if (key in outputs or digest!=by_key[key].digest() or count!=PAGES[arm.env["RENDER_MODE"]]
                        or preview!=expected(by_key[key],count)):
                    raise ValueError("Incorrect report")
                outputs[key] = digest
            exit_state = state(arm)
            end = frames[i][-1]
            result = dict(run=run.uid,identity=arm.identity,final_identity=arm.identity,restart_count=0,
                           operator_stop=False,observed_until=end["elapsed"],utc_origin=origin,
                           retries=sum(len(r["attempt_status"])-1 for r in responses),
                          responses=responses,receipts=receipts,outputs=outputs,frames=frames[i],
                          exit_at=None,exit_code=None,oom=False,enospc=False,lost_progress=False)
            if exit_state:
                result.update(exit_at=exit_state.pop("finished")-origin,**exit_state,
                              lost_progress=end["completed"]<end["accepted"] and end["elapsed"]-end["measured"]>5)
            results.append(result)
        for proc in clients+readers:
            if proc.wait(timeout=10):
                raise RuntimeError("Trial observer failed")
        return run,results


def calibrate():
    for seed,mode in enumerate(("memory","scratch"),4100):
        with pair(mode) as (arms,_):
            run,results = measure(arms,seed,[i/2 for i in range(240)],130)
            for arm,r in zip(arms,results,strict=True):
                try:
                    observed = inspect_arm(run,r,arm.env["SIGNING"])
                except ValueError as exc:
                    observed = dict(invalid=str(exc))
                print(json.dumps(dict(mode=mode,seed=seed,exit_at=r["exit_at"],code=r["exit_code"],
                                      oom=r["oom"],enospc=r["enospc"],stalled=r["lost_progress"],
                                      reports=len(r["outputs"]),attempts=len(r["responses"]),witness=observed)),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role",nargs="?",choices=("client","observer"))
    parser.add_argument("--calibrate",action="store_true")
    args = parser.parse_args()
    if args.calibrate:
        calibrate()
    elif args.role:
        {"client":client,"observer":observer}[args.role]()
    else:
        parser.error("Specify --calibrate")
