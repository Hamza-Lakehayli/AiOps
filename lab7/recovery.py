"""Post-confirmation restricted recovery times on a separate mitigation cohort."""

from .metrics import interval
from .workloads import END

CAP = 600


def followup(passive,treated,actions):
    if not passive:
        return {"status":"negative"}
    first = passive[0]
    start = first["confirmed"]
    if start+CAP>END:
        return {"status":"late_confirmation"}
    if (not treated or treated[0]["confirmed"]!=start or treated[0]["onset"]!=first["onset"]
            or any(a["start"]<start for a in actions)):
        raise ValueError("Non-identical histories at confirmation")
    def duration(event):
        return min(CAP,(event["recovered"] or END)-start)
    return dict(status="paired",passive=duration(first),treated=duration(treated[0]))


def summarize(rows,draws,enabled):
    base = [r.get("passive",0) for r in rows]
    treated = [r.get("treated",0) for r in rows]
    count = sum(r["status"]=="paired" for r in rows)
    supported = enabled and count>=50 and sum(base)>0
    change = 1-sum(treated)/sum(base) if supported else None
    return dict(runs=len(rows),supported=supported,matched=count,
                late=sum(r["status"]=="late_confirmation" for r in rows),
                passive_mean=sum(base)/count if count else None,
                treated_mean=sum(treated)/count if count else None,
                reduction=change,target_met=change is not None and change>=.3,
                reduction_95=interval([a-b for a,b in zip(base,treated)],base,draws) if supported else None)
