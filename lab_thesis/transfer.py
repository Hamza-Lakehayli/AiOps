"""Fresh transfer trials. The observation path has no scenario or treatment argument."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

from lab86 import score,stack,study
from lab87 import study as catalog
from ops84.policy import compile_policy
from ops86.monitor import Monitor
from ops87.onboard import compile_documents
from ops87.otel import normalize


def observe(policy,events):
    with TemporaryDirectory() as tmp:
        now = 0
        monitor = Monitor(Path(tmp),18794,lambda:now)
        monitor.register("transfer","Essai externe",None,policy)
        app = monitor.apps["transfer"]
        app.learner.clock = app.learner.journal.clock = monitor.clock
        first = None
        for event,span,wait in events:
            if not set(event)<=set(("id","at","namespace","version","service","trace","status",
                                     "duration_ms","queue_depth","oldest_age_s")):
                raise ValueError("Unexpected controller metadata")
            if event["at"]<now:
                raise ValueError("Reordered telemetry")
            now = event["at"]
            result = monitor.ingest(app,event,span=span,lock_wait=wait)
            if result["status"]=="rejected" or result["authority"]:
                raise ValueError("Rejected observation")
            if monitor.active and first is None:
                case = next(iter(monitor.active.values()))
                first = dict(service=case["service"],at=case["opened"],
                             missing=case["evidence"]["missing"],
                             mechanism=case["evidence"].get("database",{}).get("mechanism"))
        return first


def fresh(receipts,started,ended):
    times = [r["end"] for r in receipts]
    if (not times or times!=sorted(set(times)) or
            any(not started-1<=r["start"]/1e9<=r["end"]/1e9<=ended+1
                or not r["matched"] or r["status"]!=200 for r in receipts)):
        raise ValueError("Stale or invalid receipt")
    return sha256(json.dumps(times).encode()).hexdigest()


def postgres():
    policy = compile_documents([catalog.DOC],catalog.NAMESPACE)
    started = time()
    log = catalog.run_lab(False)
    episodes = log["episodes"]
    rows = [r for batch in episodes for r in batch]
    digest = fresh(rows,started,time())
    if len(rows)!=120 or len(episodes)!=24 or any(len(batch)!=5 for batch in episodes):
        raise ValueError("Incomplete receipts")
    observations = []
    for batch in episodes:
        events = []
        for r in batch:
            item, = normalize(policy,"traces",catalog.payload(r,True),r["end"]/1e9)
            events.append(item)
        first = observe(policy,events)
        observations.append(dict(first=first,missing_wait=sum(r["wait"] is None for r in batch),
                                 delay=round(first["at"]-batch[0]["start"]/1e9,3) if first else None))
    # Labels are joined only after every episode has been observed.
    for row,label in zip(observations,catalog.schedule(),strict=True):
        row.update(label=label,control=label in ("brief","normal"),target="catalog")
    return dict(application="PostgREST",receipts=len(rows),digest=digest,observations=observations)


def voting():
    policy = compile_policy([study.DOC],study.NAMESPACE)
    started = time()
    log = stack.exercise()
    total = score.validate(log)
    windows = log[1:-1]
    if not started-1<=windows[0]["start"]<windows[-1]["start"]<=time()+1:
        raise ValueError("Stale voting receipts")
    observations = []
    for row in windows:
        first = observe(policy,((e,None,None) for e in score.events(policy,row["samples"])))
        observations.append(dict(first=first,delay=round(first["at"]-row["samples"][2]["issued"],3) if first else None))
    for row,label in zip(observations,score.SCHEDULE,strict=True):
        row.update(label=label,control=label=="training" or label.endswith("_short"),
                   target=score.TARGET.get(label.split("_")[0]))
    return dict(application="Voting",receipts=total,digest=sha256(json.dumps(log).encode()).hexdigest(),
                observations=observations)


def metrics(rows):
    adverse = [r for r in rows if not r["control"]]
    controls = [r for r in rows if r["control"]]
    return dict(sustained=len(adverse),first_correct=sum(bool(r["first"]) and r["first"]["service"]==r["target"]
                                                        for r in adverse),
                misses=sum(not r["first"] for r in adverse),controls=len(controls),
                false_alarms=sum(bool(r["first"]) for r in controls),
                locks_supported=sum(r["label"]=="lock" and bool(r["first"]) and
                                    r["first"]["mechanism"]=="relation_lock" for r in rows),
                false_lock_attribution=sum(r["label"]!="lock" and bool(r["first"]) and
                                           r["first"]["mechanism"]=="relation_lock" for r in rows))


def run():
    # The voting controller explicitly rejects runs crossing a six-hour learning regime.
    start = (int(time())//60+1)*60
    collect = postgres if start//21600!=(start+60*len(score.SCHEDULE)-1)//21600 else voting
    seen = set()
    for _ in range(3):
        uid = uuid4().hex
        trial = collect()
        if trial["digest"] in seen:
            raise ValueError("Reused trial")
        seen.add(trial["digest"])
        print(json.dumps(dict(uid=uid,summary=metrics(trial["observations"]),**trial)),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fresh",action="store_true",required=True)
    parser.add_argument("--repetitions",type=int,choices=[3],required=True)
    parser.parse_args()
    run()
