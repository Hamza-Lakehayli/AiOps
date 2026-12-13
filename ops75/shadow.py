"""Redacted read-only tail of the V7 projection, independent of the action controller."""

import argparse
from contextlib import closing
from datetime import datetime,timezone
import json
import sqlite3
import time

from lab7.selection import Notifications
from lab7 import evidence
from lab75 import fit,protocol
from ops7.profile import load_profile
from . import detection,forecast
from .features import features
from .observations import Bin,STEP,visibility

SCOPE="pilot/lab"
HISTORY=1800


def bins(records,tick,width=HISTORY):
    """Project only data committed before its decision deadline.

    Business events can arrive after their event-time bin (worker sampling every
    five seconds). Assign them to the first subsequent available decision bin;
    retain their original completion time and elapsed duration. Late data are
    never attributed to an already published earlier window.
    """
    groups={}
    seen=set()
    for received,available,event in records:
        at=datetime.fromisoformat(event["at"]).timestamp()
        if (not tick-width<=at<tick or not received<=available<=tick or received<at-5 or available-at>30
                or event["service"] not in ("gateway","fulfilment")):
            continue
        key=event["service"],event["id"]
        if key in seen:
            continue
        seen.add(key)
        boundary=max(int(at//STEP+1)*STEP, int(-(-available//STEP))*STEP)
        group=groups.setdefault(boundary,dict(metrics={},calls=[],finished=[]))
        data=event["data"]
        if event["kind"]=="metric":
            group["metrics"][event["service"],data["name"]]=(at,data["value"])
        elif event["kind"]=="business":
            if event["service"]=="gateway" and data["stage"]=="checkout" and data["result"]!="declined":
                group["calls"].append((201 if data["result"]=="ok" else 500,data["elapsed_ms"]))
            elif event["service"]=="fulfilment" and data["stage"]=="completed":
                group["finished"].append((at,data["elapsed_ms"]/1000))
    result=[]
    for end in range(tick-width+STEP,tick+1,STEP):
        group=groups.get(end)
        if not group:
            result.append(Bin(end))
            continue
        def metric(service,name):
            sample=group["metrics"].get((service,name))
            return sample[1] if sample and 0<end-sample[0]<=10 else None
        calls=tuple(group["calls"]) if metric("gateway","heartbeat")==1 else None
        if metric("fulfilment","heartbeat")!=1:
            result.append(Bin(end,calls))
            continue
        result.append(Bin(end,calls,*(metric("fulfilment",k) for k in
                          ("queue_depth","oldest_age","arrivals","completions")),tuple(sorted(group["finished"]))))
    return result


def read_bins(path,tick):
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.5)) as db:
        db.execute("PRAGMA query_only=ON")
        rows=db.execute("""SELECT received,available,payload FROM outbox o JOIN projection p ON p.seq=o.seq
            WHERE o.scope=? AND o.service IN ('gateway','fulfilment') AND p.history_only=0
            AND received>=? AND received<=? AND available<=? ORDER BY available,o.seq""",
                        (SCOPE,tick-HISTORY-5,tick,tick))
        return bins(((received,available,json.loads(payload)) for received,available,payload in rows),tick)


def inspect(rows,tick,report,bundle,now=time.time):
    output=dict(mode="read_only_shadow",authority=False,tick=tick,visibility="unknown",forecast=None,
                service="fulfilment",reason="no_projection",decisions=[])
    if not rows or rows[-1].end!=tick:
        return output
    detector=detection.Detector()
    for row in rows:
        decisions=detector.update(row)
    output["decisions"]=decisions
    levels={}
    for name in ("worker","gateway"):
        state,valid=visibility(rows[-180:],name)
        levels[name]=dict(state=state,coverage=len(valid)/180,age_s=tick-valid[-1].end+STEP if valid else None)
    output["sources"]=levels
    output["visibility"]=levels["worker"]["state"]
    policy=report["policy"]["selected"]
    enabled=policy["method"]!="never"
    candidate=policy if enabled else report["policy"]["diagnostic"]
    minute=tick-tick%60
    end=len(rows)-(tick-minute)//5
    sequence=[(rows[i-1].end,features(rows[i-180:i])) for i in range(end,179,-12)][::-1]
    if not sequence or sequence[-1][1] is None or output["visibility"]=="unknown":
        output["reason"]="insufficient_telemetry"
        return output
    values=forecast.score(bundle,[x for _,x in sequence])
    engine=Notifications(candidate)
    fired=False
    for (t,_),scores in zip(sequence,values,strict=True):
        # Reconstruct streak and cooldown without publishing historical events.
        fired=engine.emit(t,scores,t+fit.LAG)
    current=sequence[-1][1]
    elapsed=now()-minute
    output["drift"]=forecast.drift(current,bundle["bands"])
    output["anomaly"]=current["age_mad"]>3
    output["signals"]={k:current[k] for k in ("depth","age","velocity","acceleration","deadline_margin",
                                             "drain_s","service_trend","demand_trend")}
    delay=decisions[-1]
    delay["status"]=detection.status(delay["visibility"],delay["state"],anomaly=output["anomaly"])
    if not 0<=elapsed<=10:
        output["reason"]="outside_publication_window"
        return output
    signal=values[-1].get(candidate["method"])
    flag=enabled and fired
    output.update(reason="shadow_only" if enabled else "selection_failed",
                  forecast=dict(method=candidate["method"],value=signal,threshold=candidate["threshold"],
                                at=minute,age_s=round(elapsed,3),lead_s=[300,600],diagnostic=not enabled,
                                warning=flag))
    delay["status"]=detection.status(delay["visibility"],delay["state"],forecast=flag,
                                      anomaly=current["age_mad"]>3)
    return output


def run(root,samples):
    if not 1<=samples<=720:
        raise ValueError("Expected 1 to 720 five-second samples")
    report,bundle=fit.load(root)
    path=load_profile().home/"platform.sqlite"
    # Only a digest-verified offline decision may be displayed; it is not permission to page.
    offline="not_evaluated"
    if (root/"evaluation").exists():
        from lab75 import evaluate
        evidence.verify(root/"evaluation",evaluate.inputs(root))
        offline=evidence.read(root/"evaluation/report.json")["decision"]["offline"]
    previous=None
    last_forecast=None
    for i in range(samples):
        if previous is not None:
            time.sleep(max(0,previous+5-time.time()))
        tick=int(time.time()//5)*5
        if previous is not None and tick<=previous:
            raise ValueError("Clock reversed")
        previous=tick
        try:
            result=inspect(read_bins(path,tick),tick,report,bundle)
        except sqlite3.Error:
            result=dict(mode="read_only_shadow",tick=tick,authority=False,reason="storage_unavailable",
                        visibility="unknown",forecast=None)
        result["offline_verdict"]=offline
        if result.get("forecast"):
            if result["forecast"]["at"]==last_forecast:
                result["forecast"]=None
                result["reason"]="already_observed"
            else:
                last_forecast=result["forecast"]["at"]
        result["utc"]=datetime.fromtimestamp(tick,timezone.utc).isoformat()
        print(json.dumps(result,allow_nan=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["inspect"])
    parser.add_argument("--study",required=True)
    parser.add_argument("--samples",type=int,default=1)
    args=parser.parse_args()
    run(protocol.study(args.study),args.samples)
