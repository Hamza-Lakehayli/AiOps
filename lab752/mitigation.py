"""Offline sensitivity only. No authority or runtime client; never count early prevention."""

from lab7 import truth
from lab7.replay import simulate
from lab7.workloads import END
from lab7.metrics import interval
from ops7.windows import percentile

CAP=600
SETUP=30
LEASE=300
PREP_TTL=240
ARMS=("passive","fixed","prepared")


def schedules(page,notices):
    """Use detector publications only, including false positives. One hypothetical lease."""
    eligible=[t for t,_ in notices if page is not None and 0<=page-t<=PREP_TTL]
    first=min(eligible,default=None)
    fixed=page+SETUP if page is not None else None
    prepared=max(page,first+SETUP) if first is not None else fixed
    return {"fixed":fixed,"prepared":prepared},first


def _lease(start):
    return [] if start is None or start>=END else [(start,min(start+LEASE,END))]


def _service(tape,run,base,start):
    n=len(tape.offers)
    if (run.digest!=tape.digest or run.end!=END or len(run.finishes)!=n or len(run.keys)!=n
            or sorted(run.keys)!=list(range(n)) or run.keys!=base.keys or run.arrivals!=base.arrivals
            or run.attempts!=base.attempts or len(run.arrivals)!=n):
        raise ValueError("Unpaired customer history")
    if any(t<at or (t!=old and (start is None or min(t,old)<start))
           for t,old,at in zip(run.finishes,base.finishes,run.arrivals,strict=True)):
        raise ValueError("Invalid completion or changed pre-service history")
    delays=[min(done,END)-tape.offers[key][0] for key,done in zip(run.keys,run.finishes,strict=True)]
    return dict(completed=sum(t<=END for t in run.finishes),delay_s=sum(delays),p95_s=percentile(delays),
                cost_s=sum(b-a for a,b in _lease(start)),starts=int(bool(_lease(start))),
                unavailable=int(bool(_lease(start)) and not tape.recipe.reserve_available))


def _recovery(spans):
    if not spans:
        return None
    first=spans[0]
    return min(CAP,(first["recovered"] or END)-first["confirmed"])


def compare(tape,base,spans,page,notices):
    schedule,warning=schedules(page,notices)
    first=spans[0]["confirmed"] if spans else None
    reason="paired"
    if first is None:
        reason="no_incident"
    elif first+CAP>END:
        reason="censored"
    elif any(start is not None and start<first for start in schedule.values()):
        reason="premature"
    result=dict(status=reason,preparation_s=page-warning if warning is not None else 0,
                prepared_in_time=warning is not None and page-warning>=SETUP,
                no_page=page is None,offered=len(tape.offers),arms={})
    cache={None:(base,spans)}
    for name in ARMS:
        start=schedule.get(name)
        if start not in cache:
            run=simulate(tape,_lease(start))
            changed=run.finishes!=base.finishes
            actual=([e for e in truth.episodes(run.attempts,run.jobs(),0,END)["episodes"]
                     if e["family"]=="fulfilment_delay"] if changed else spans)
            cache[start]=(run,actual)
        run,actual=cache[start]
        record=_service(tape,run,base,start)
        if reason=="paired" and (not actual or actual[0]["confirmed"]!=first or actual[0]["onset"]!=spans[0]["onset"]):
            raise ValueError("Changed onset or confirmation: cannot score as mitigation")
        record.update(recovery_s=_recovery(actual) if reason=="paired" else None,
                      induced=int(bool(actual) and not spans),
                      late_jobs=sum(t-at>120 for at,t in zip(run.arrivals,run.finishes)))
        result["arms"][name]=record
    return result


def aggregate(items,draws):
    from collections import Counter
    statuses=Counter(r["status"] for r in items)
    paired=statuses["paired"]
    out=dict(runs=len(items),status=statuses,prepared_in_time=sum(r["prepared_in_time"] for r in items),
             preparation_s=sum(r["preparation_s"] for r in items),
             missed_pages=sum(r["no_page"] and r["status"]=="paired" for r in items),
             offered=sum(r["offered"] for r in items),arms={},comparisons={},authority=False)
    recovery={}
    for arm in ARMS:
        rows=[r["arms"][arm] for r in items]
        recovery[arm]=[r["recovery_s"] or 0 for r in rows]
        totals={k:sum(r[k] for r in rows) for k in ("completed","starts","cost_s","delay_s","unavailable",
                                                  "induced","late_jobs")}
        totals["mean_run_p95_s"]=sum(r["p95_s"] for r in rows)/len(rows)
        totals["restricted_recovery_s"]=sum(recovery[arm])/paired if paired else None
        out["arms"][arm]=totals
    for name in ("passive","fixed"):
        delta=[a-b for a,b in zip(recovery[name],recovery["prepared"],strict=True)]
        base=sum(recovery[name])
        out["comparisons"][name]=dict(reduction=sum(delta)/base if base else None,
            reduction_95=interval(delta,recovery[name],draws),supported=paired>=50 and base>0,
            slower_pairs=sum(v<0 for v in delta),faster_pairs=sum(v>0 for v in delta))
    return out
