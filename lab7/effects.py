"""Paired service effects. Job counts, costs and delays include failed starts."""

from collections import Counter
from math import ceil

from ops7.policy import DELAY,LIFETIME,LIMIT,SPACING
from .metrics import interval
from .truth import episodes
from .workloads import END


def label(run):
    return [e for e in episodes(run.attempts,run.jobs(),0,END)["episodes"] if e["family"]=="fulfilment_delay"]


def inspect_trial(tape,trial,base=None,spans=None):
    r = trial.run
    if (r.digest!=tape.digest or r.end!=END or len(r.keys)!=len(tape.offers)
            or sorted(r.keys)!=list(range(len(tape.offers))) or len(r.finishes)!=len(r.keys)
            or len(r.arrivals)!=len(r.keys) or any(done<at for at,done in zip(r.arrivals,r.finishes))):
        raise ValueError("Lost, duplicated, premature or unpaired job")
    if base and (r.keys!=base.keys or r.attempts!=base.attempts or r.arrivals!=base.arrivals):
        raise ValueError("Offered load or acceptance changed")
    starts = []
    for lease in trial.leases:
        start = lease["start"]
        if (start-lease["alert"]!=DELAY or not 0<lease["end"]-start<=LIFETIME
                or lease["end"]>END or (starts and start-starts[-1]<SPACING)
                or sum(t>start-3600 for t in starts)>=LIMIT):
            raise ValueError("Lease budget breach")
        starts.append(start)
    if base:
        first = starts[0] if starts else END+1
        if any(a!=b and min(a,b)<first for a,b in zip(base.finishes,r.finishes)):
            raise ValueError("Changed history before first action")
    if spans is None or (base and r.finishes!=base.finishes):
        spans = label(r)
    restricted,completed = Counter(),Counter()
    for key,done in zip(r.keys,r.finishes,strict=True):
        delay = round((min(done,END)-tape.offers[key][0])*1000)
        restricted[delay]+=1
        if done<=END:
            completed[delay]+=1
    return dict(arrived=len(r.keys),completed=completed.total(),pending=len(r.keys)-completed.total(),
                errors=sum(c>=500 for _,c,_ in r.attempts),timeouts=sum(c==504 for _,c,_ in r.attempts),
                attempts=len(r.attempts),delay_ms=sum(k*v for k,v in restricted.items()),
                delayed_s=sum((s["recovered"] or END)-s["onset"] for s in spans),
                failures=sum(not l["available"] for l in trial.leases),starts=len(starts),
                cost_s=sum(l["end"]-l["start"] for l in trial.leases),leases=trial.leases,
                onset=spans[0]["onset"] if spans else None,episodes=len(spans),reason=trial.reason,
                restricted=restricted,finished=completed)


def classify(baseline,treated):
    before,after = baseline["onset"],treated["onset"]
    lease = treated["leases"][0] if treated["leases"] else None
    lead = before-lease["start"] if before is not None and lease else None
    if before is None:
        kind = "neither" if after is None else "induced"
    elif after is not None:
        kind = "displaced" if after>before else "both"
    elif lead is None:
        raise ValueError("Unexplained change")
    else:
        kind = "early" if lead>0 else "interrupted"
    return dict(kind=kind,lead=lead,alert_lead=before-lease["alert"] if lead is not None else None,
                unnecessary=treated["starts"] if before is None else 0,
                early_net=int(kind=="early")-int(kind=="induced"),
                net=int(before is not None)-int(after is not None))


def percentiles(hist):
    if not hist:
        return None
    out = []
    for fraction in (.5,.95):
        limit = ceil(hist.total()*fraction)
        count = 0
        for delay,number in sorted(hist.items()):
            count += number
            if count>=limit:
                out.append(delay)
                break
    return out


def aggregate(rows,draws):
    totals = {key:sum(r[key] for r in rows) for key in ("arrived","completed","pending","attempts",
              "errors","timeouts","delay_ms","delayed_s","episodes","starts","cost_s","failures")}
    kinds = Counter(r["pair"]["kind"] for r in rows)
    delays = {}
    for key in ("restricted","finished"):
        hist = Counter()
        for row in rows:
            hist.update(row[key])
        delays[key+"_ms_p50_p95"] = percentiles(hist)
    net = [r["pair"]["net"] for r in rows]
    early = [r["pair"]["early_net"] for r in rows]
    denominator = [1]*len(rows)
    return dict(**totals,**delays,runs=len(rows),positive=sum(r["onset"] is not None for r in rows),
                pairs={k:kinds[k] for k in ("early","interrupted","both","displaced","induced","neither")},
                unnecessary=sum(r["pair"]["unnecessary"] for r in rows),
                duty=totals["cost_s"]/(len(rows)*END),net_per_100=100*sum(net)/len(rows),
                net_95=interval(net,denominator,draws),early_95=interval(early,denominator,draws),
                cost_per_net_s=totals["cost_s"]/sum(net) if sum(net)>0 else None)
