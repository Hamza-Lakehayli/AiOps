"""Replay the sealed V8.7 receipts with/without direct waits. No new field trial."""

from collections import Counter
import json

from lab7 import evidence
from lab87 import study
from ops84.stream import Monitor
from ops87.otel import normalize
from ops87.signals import diagnose
from ops88.agents import coordinate
from ops88.reasoning import references


def episode(policy, rows, include_wait):
    detector = Monitor(policy)
    streak = 0
    for row in rows:
        now = row["end"]/1e9
        (event,_,wait), = normalize(policy,"traces",study.payload(row,include_wait),now)
        report = detector.ingest(event,now)
        if report["status"]=="rejected":
            raise ValueError("Rejected receipt")
        streak = streak+1 if report["status"]=="symptom" else 0
        if streak != 2:
            continue
        db = diagnose(policy,event,report,wait)
        report["database"] = db
        report["citations"][db["document"]] = policy["references"][db["document"]]
        case = dict(service=event["service"],app="catalog",opened=now,evidence=report)
        result = coordinate(case)
        checked = 0
        for h in result["candidates"]:
            for ref in references(h):
                entry = result["entries"][ref]
                if entry["source"] not in {*report["evidence"],report["trigger"]}:
                    raise ValueError("Unknown observation")
                for key in entry["documents"]:
                    if report["citations"][key] != policy["references"][key]:
                        raise ValueError("Incorrect passage")
                    checked += 1
        if result["authority"] or not checked:
            raise ValueError("Unverified case")
        lock, = [h for h in result["candidates"] if h["cause"]=="relation_lock"]
        return lock["state"],checked
    return "no_incident",0


def replay():
    root = study.ROOT/"artifacts/v87/generalize02"
    protocol = evidence.verify(root/"protocol",study.inputs())
    collection = evidence.verify(root/"collection",dict(protocol=protocol))
    release = evidence.verify(root/"release",dict(collection=collection))
    if release!="5546e2a9115f1351c4725a63620c65596ab6acef1896278d1c2589ae8d83ec6c":
        raise ValueError("Wrong reference collection")
    frozen = evidence.read(root/"protocol/report.json")
    rows = evidence.read(root/"collection/report.json")["episodes"]
    arms = {}
    for arm,enriched in (("latency_only",False),("measured_wait",True)):
        outputs = [episode(frozen["policy"],batch,enriched) for batch in rows]
        counts = {}
        for group,(state,_) in zip(frozen["schedule"],outputs,strict=True):
            counts.setdefault(group,Counter())[state] += 1
        arms[arm] = dict(lock_evidence=counts,document_checks=sum(n for _,n in outputs))
    return dict(source=release,arms=arms,receipts=sum(map(len,rows)),new_observations=0,authority=False,
                code=evidence.code("lab88.replay","ops88.agents","ops88.reasoning"))


if __name__=="__main__":
    print(json.dumps(replay(),sort_keys=True,indent=2))
