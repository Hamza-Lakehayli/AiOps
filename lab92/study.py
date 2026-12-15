"""transport01 — isolated paired live delivery and forced restart assessment."""

import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event,Thread
from time import monotonic,process_time,sleep,time
from unittest.mock import patch
from uuid import uuid4

import psutil

from lab7 import evidence
from ops7.profile import ROOT
from ops84.policy import compile_policy
from ops86.monitor import Monitor
from ops92.envelope import prepare
from ops92.replay import replay


PROTOCOL = ROOT/"docs/plans/v92-transport-study.md"
COMPOSE = ROOT/"infra/compose.v92.yml"
DOC = ROOT/"knowledge/cold-start/dispatch.md"
PUBLISHED = ROOT/"docs/evidence/v92-transport01.json"
STUDY = ROOT/"artifacts/demo/v92/transport01"
SCOPES = ("alpha","beta")
RATES = (5,20)


def inputs():
    return dict(code=evidence.code("lab92.study","ops92.envelope","ops92.outbox","ops92.stream",
                "ops92.metrics","ops92.sources","ops92.archive","ops92.replay","ops86.monitor",
                "ops86.queues","ops86.forecasts","ops84.stream","ops85.stream","ops88.agents"),
                protocol=evidence.digest(PROTOCOL),compose=evidence.digest(COMPOSE),contract=evidence.digest(DOC),
                rates=list(RATES),duration=10,outage=60,schema=1)


@contextmanager
def cluster():
    name = "transport92-"+uuid4().hex[:12]
    def compose(*args):
        return subprocess.run(["docker","compose","-p",name,"-f",str(COMPOSE),"--profile","stream",*args],
                              check=True,capture_output=True,text=True,timeout=160).stdout.strip()
    if compose("ps","-aq"):
        raise RuntimeError("Refuse nonempty project")
    try:
        compose("up","-d","--wait","kafka")
        yield compose
    finally:
        compose("down","--volumes","--timeout","10")


def workspace(home,mode):
    m = Monitor(home,18920,transport=mode)
    for name in SCOPES:
        if name not in m.apps:
            m.register(name,name,None,compile_policy([DOC],"study/local/dispatch/"+name))
    return m


def event(index,at):
    name = SCOPES[index%2]
    hot = (index//2+(4 if name=="beta" else 0))%10<2
    return name,dict(namespace="study/local/dispatch/"+name,id=str(index//2),service="routing",version="v3",
                     at=at,cpu_ratio=.96 if hot else .31,db_wait_ms=4,db_used=1,duration_ms=5)


def wait(predicate):
    deadline = monotonic()+45
    while not predicate():
        if monotonic()>=deadline:
            return False
        sleep(.05)
    return True


def percentile(values,q):
    return round(sorted(values)[ceil(len(values)*q)-1]*1000,3) if values else None


def incidents(m):
    with m.lock:
        return [(case["app"],case["service"],case["reason"],case["evidence"]["trigger"],
                 bool(case["resolved"]),case["authority"]) for case in m.incidents.values()]


def reconcile(expected,rows,reference,observed):
    wanted = Counter(expected.keys())
    actual = Counter((row["app"],row["uid"]) for row in rows if row["state"]=="processed")
    mismatched = sum(row["result"]!=expected.get((row["app"],row["uid"])) for row in rows)
    return dict(lost=sum((wanted-actual).values()),extra=sum((actual-wanted).values()),
                different=mismatched,incident_parity=reference==observed,
                duplicate_decisions=len(observed)-len({(r[0],r[3]) for r in observed}),
                unauthorized=sum(bool(r[-1]) for r in observed+reference))


def controls(m):
    name,first = event(0,time())
    app = m.apps[name]
    # Match the actual first receipt, including its original timestamp.
    first["at"] = app.samples[0]["at"]
    records = [first,dict(first,cpu_ratio=.5),dict(first,version="v9"),dict(first,at=time()-61)]
    return [m.ingest(app,r).get("reason","accepted") for r in records]


def paired(home,rate):
    direct,stream = (workspace(home/mode,mode) for mode in ("direct","kafka"))
    s = stream.stream
    expected,latency = {},[]
    peak = max_age = max_depth = 0
    proc = psutil.Process()
    slow_started,slow_done = Event(),Event()
    def slow(case):
        slow_started.set()
        slow_done.wait(2)
        slow_done.set()
        return dict(case["investigation"],status="local")
    advisor = None
    hook = patch("ops86.monitor.prioritize",slow)
    if rate==RATES[0]:
        stream.advisor = "local"
        hook.start()
        advisor = Thread(target=stream.investigate,daemon=True)
        advisor.start()
    s.start()
    try:
        n = rate*10
        cpu = process_time()
        before = monotonic()
        start = time()
        concurrent = False
        for index in range(n):
            sleep(max(0,before+index/rate-monotonic()))
            name,e = event(index,time())
            app = direct.apps[name]
            uid = prepare(app.policy,e,None,None,e["at"])["source_id"]
            then = monotonic()
            baseline = direct.ingest(app,e)
            latency.append(monotonic()-then)
            expected[name,uid] = baseline["status"]
            result = stream.ingest(stream.apps[name],e)
            if result["status"]!="queued" or baseline["status"]=="rejected":
                raise ValueError("Unexpected intake rejection")
            if slow_started.is_set() and not slow_done.is_set() and len(stream.apps[name].samples)>2:
                concurrent = True
            if index%rate==0:
                backlog = s.box.status()
                max_age = max(max_age,backlog["oldest_s"])
                max_depth = max(max_depth,backlog["pending"])
                peak = max(peak,proc.memory_info().rss)
        elapsed = max(10,monotonic()-before)
        drained = wait(lambda:s.box.status()["pending"]==0)
        total = max(10,monotonic()-before)
        process = process_time()-cpu
        archived = wait(lambda:sum(len(s.archive.read(stream.apps[k].policy)["records"]) for k in SCOPES)==n)
        rows = s.box.rows(limit=n+1)
        audit = reconcile(expected,rows,incidents(direct),incidents(stream))
        modes = {}
        for mode,durations,period in (
            ("direct",latency,elapsed),
            ("kafka",[r["processed"]-r["received"] for r in rows if r["processed"] is not None],total)):
            modes[mode] = dict(rate=round(len(durations)/period,3),p50_ms=percentile(durations,.5),
                               p95_ms=percentile(durations,.95),processed=len(durations))
        return dict(target=rate,submitted=n,modes=modes,drained=drained,archived=archived,
                    input_digest=sha256(json.dumps(sorted(expected.items())).encode()).hexdigest(),
                    samples=[dict(direct=len(direct.apps[k].samples),kafka=len(stream.apps[k].samples))
                             for k in SCOPES],incidents=len(incidents(stream)),audit=audit,
                    controls=[controls(m) for m in (direct,stream)],max_pending=max_depth,
                    max_age_s=round(max_age,3),peak_sampled_mib=round(peak/2**20,2),
                    cpu_s=round(process,3),elapsed_s=round(time()-start,3),
                    slow_task_overlap=concurrent if rate==RATES[0] else None)
    finally:
        stream.stop.set()
        if advisor:
            stream.ready.set()
            advisor.join(3)
            hook.stop()
        s.join()


def interrupted(home,compose):
    compose("stop","--timeout","5","kafka")
    stopped = monotonic()
    # Terminate the writer process normally after the last local commit.
    code = """from lab92.study import workspace,event,Path,time
import sys
m=workspace(Path(sys.argv[1]),"kafka")
for i in range(12):
    name,e=event(i,time())
    if m.ingest(m.apps[name],e)["status"]!="queued": raise RuntimeError("no receipt")
print(m.stream.box.status()["pending"])
"""
    result = subprocess.run([sys.executable,"-c",code,str(home)],check=True,timeout=25,capture_output=True,text=True)
    receipts = int(result.stdout)
    m = workspace(home,"kafka")
    s = m.stream
    s.start()
    try:
        # Keep the dedicated broker down for the registered duration.
        Event().wait(max(0,60-(monotonic()-stopped)))
        backlog = s.box.status()
        outage = monotonic()-stopped
        compose("start","--wait","kafka")
        restart = monotonic()
        drained = wait(lambda:s.box.status()["pending"]==0)
        recovered = monotonic()-restart
        archived = wait(lambda:sum(len(s.archive.read(m.apps[k].policy)["records"]) for k in SCOPES)==receipts)
        rows = s.box.rows()
        before = incidents(m)
        count = sum(len(replay(m.apps[k].policy,s.archive)["observations"]) for k in SCOPES)
        isolated = not before and not incidents(m) and all(not m.apps[k].samples and
                   not m.apps[k].learner.journal.inspect()["revision"] for k in SCOPES)
        for i in range(20,24):
            name,e = event(i,time())
            if m.ingest(m.apps[name],e)["status"]!="queued":
                raise ValueError("No fresh receipt")
        resumed = wait(lambda:s.box.status()["pending"]==0)
        return dict(seconds=round(outage,3),acknowledged=receipts,pending=backlog["pending"],
                    oldest_s=round(backlog["oldest_s"],3),recovery_s=round(recovered,3),drained=drained,
                    quarantined=sum(r["state"]=="quarantined" and r["result"]=="historical" for r in rows),
                    archived=archived,replayed=count,isolated=isolated,resumed=resumed,
                    fresh=sum(len(m.apps[k].samples) for k in SCOPES),fresh_incidents=len(m.incidents))
    finally:
        m.stop.set()
        s.join()


def decision(rows,outage,full):
    expected = ["duplicate","id_conflict","version","clock"]
    if not full or [r["target"] for r in rows]!=list(RATES):
        return "hold"
    for r in rows:
        a = r["audit"]
        if (not a["incident_parity"] or any(a[k] for k in ("lost","extra","different","duplicate_decisions","unauthorized"))
                or not r["drained"] or not r["archived"] or not r["incidents"] or r["controls"]!=[expected,expected]
                or r["slow_task_overlap"] is False or any(x["direct"]!=x["kafka"] for x in r["samples"])
                or any(mode["rate"]<.9*r["target"] or mode["processed"]!=r["submitted"] for mode in r["modes"].values())):
            return "hold"
    if (outage["seconds"]<60 or not all(outage[k] for k in ("drained","archived","isolated","resumed"))
            or any(outage[k]!=12 for k in ("acknowledged","pending","quarantined","replayed"))
            or outage["fresh"]!=4 or outage["fresh_incidents"]!=1):
        return "hold"
    return "review_only"


def capacity(home):
    m = workspace(home,"kafka")
    m.stream.box.max_bytes = 1
    name,e = event(0,time())
    return m.ingest(m.apps[name],e).get("reason")=="spool_full" and not m.stream.box.rows()


def build(_stage):
    rows = []
    with TemporaryDirectory() as tmp,cluster() as compose:
        root = Path(tmp)
        full = capacity(root/"capacity")
        for rate in RATES:
            rows.append(paired(root/str(rate),rate))
        outage = interrupted(root/"restart",compose)
    return dict(load=rows,outage=outage,full_refused=full,decision=decision(rows,outage,full),authority=False)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run","verify"])
    parser.add_argument("--study",choices=["transport01"],required=True)
    args = parser.parse_args()
    if args.command=="run":
        result = evidence.publish(STUDY,inputs(),build)
        print(json.dumps(result,indent=2))
    else:
        seal = evidence.verify(STUDY,inputs())
        report = evidence.read(STUDY/"report.json")
        if evidence.read(PUBLISHED)!=dict(seal=seal,report=report):
            raise ValueError("Published evidence mismatch")
        print(seal,report["decision"])
