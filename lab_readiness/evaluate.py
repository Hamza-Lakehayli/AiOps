"""Paired event-time evaluation. Only the scorer sees unobserved outcomes."""

from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory

from ops86.monitor import Monitor


START = 1800000000
PROFILES = ("gradual","step","short","plateau","reversal","gap","mixed_http","sustained_http")
SEEDS = {"development":range(20),"holdout":range(100,120)}


def tape(profile, seed=None):
    """(relative second, source value, response status or None for host, visible)."""
    rng = Random(seed) if seed is not None else None
    if profile.endswith("_http"):
        calls = [(404,12),(200,750)] if profile=="mixed_http" else [(503,12)]*4
        values = [(200,12)]*5+calls+[(200,12)]*5
        return [(2*i,v+(rng.randint(-5,5) if rng else 0),s,True) for i,(s,v) in enumerate(values)]
    values = {
        "gradual":list(range(50,94)), "step":[50]*30+[94]*4,
        "short":list(range(50,96,5))+[95]*2, "plateau":list(range(50,82))+[81]*90,
        "reversal":[50,60,70,75,89,84,80]+[70]*90,
        "gap":list(range(50,94)),
    }[profile]
    return [(2*i,v+(rng.randint(-1,1) if rng else 0),None,profile!="gap" or not 24<=i<=43)
            for i,v in enumerate(values+[45]*5)]


def truth(rows):
    # Independent external boundaries. A 4xx and a slow success are two different
    # crossings, neither a sustained outage. No detector output enters this pass.
    events, sustained = [], []
    previous, run = None, 0
    for t,v,status,_ in rows:
        if status is None:
            family = "cpu" if v>=90 else None
        elif status>=400:
            family = "http_"+str(status//100)+"xx"
        else:
            family = "duration_ms" if v>=500 else None
        run = run+1 if previous==family else 1
        if family and run==1:
            events.append((t,family))
        if family and run==(3 if status is None else 2):
            sustained.append(events[-1])
        previous = family
    return events,sustained


def baseline(points,limit):
    """9ce1ddf: endpoints, two rising halves, 60 s history."""
    if len(points)<6 or points[-1][0]-points[0][0]<10 or any(
            b[0]-a[0]>10 for a,b in zip(points,points[1:])):
        return None
    a,m,b = points[0],points[len(points)//2],points[-1]
    if a[1]<m[1]<b[1]<limit and b[1]>=limit*.5:
        eta = (limit-b[1])*(b[0]-a[0])/(b[1]-a[1])
        if 0<eta<=180:
            return eta
    return None


def observe(rows, home, *, repeat_filter=False):
    now = START
    m = Monitor(home,18790,lambda:now)
    # Preserve the historical experiment. New comparisons opt in explicitly.
    m.forecasts.repeat_filter = repeat_filter
    app = m.apps["aiops"]
    app.learner.clock = app.learner.journal.clock = m.clock
    found = {stage:[] for stage in ("baseline","watch","proposal","detection")}
    points, seen = [], set()
    active = False
    for t,v,status,visible in rows:
        now = START+t
        if visible:
            if status is None:
                field,limit = "cpu",90
                m.host.samples.append(dict(at=now,cpu=v))
                m.detect("host","cpu",v>=limit,"CPU ≥ 90 %",dict(at=now,observed=v,threshold=90),{},3)
            else:
                field,limit = "duration_ms",500
                m.ingest(app,dict(service="http",namespace=app.policy["namespace"],version="v1",
                                  at=now,id=str(t),status=status,duration_ms=v))
            points.append((t,v))
        points = [p for p in points if p[0]>=t-60]
        eta = baseline(points,limit) if points and t-points[-1][0]<=10 else None
        if eta and not active:
            found["baseline"].append((t,field))
        active = bool(eta)
        m.update_predictions()
        for f in m.forecasts.active.values():
            for stage in ("watch","proposal"):
                if (stage,f["id"]) in seen or stage=="proposal" and not f.get("proposal"):
                    continue
                seen.add((stage,f["id"]))
                found[stage].append((t,field))
        for case in m.active.values():
            if case["id"] not in seen:
                seen.add(case["id"])
                reason = case["reason"]
                kind = "cpu" if case["app"]=="host" else "http_"+reason[5]+"xx" if reason.startswith("HTTP ") else "duration_ms"
                found["detection"].append((t,kind))
    return found


def score(rows, publications, detection=False):
    outcomes = truth(rows)[int(detection)]
    blind = {t for t,_,_,visible in rows if not visible}
    eligible = [event for event in outcomes if event[0] not in blind]
    used, times = set(), []
    duplicate = false = censored = 0
    for t,family in sorted(publications):
        matches = [(s,k) for s,k in eligible if k==family and
                   (0<=t-s<=10 if detection else 0<s-t<=180)
                   and not any(min(s,t)<=b<=max(s,t) for b in blind)]
        match = next((e for e in matches if e not in used),None)
        if match:
            used.add(match)
            times.append(abs(t-match[0]))
        elif matches:
            duplicate += 1
        elif not detection and any(t<=b<=t+180 for b in blind):
            censored += 1
        else:
            false += 1
    return dict(hits=len(used),misses=len(eligible)-len(used),false=false,duplicates=duplicate,
                censored=censored,unobserved=len(outcomes)-len(eligible),times=times,
                covered_s=2*(len(rows)-len(blind)),total_s=2*len(rows))


def summarize(results, detection=False):
    totals = {k:sum(r[k] for r in results) for k in results[0] if k!="times"}
    times = [t for r in results for t in r["times"]]
    hits = len(times)
    noise = totals["false"]+totals["duplicates"]
    def ratio(x,y):
        return round(x/y,4) if y else None
    totals.update(precision=ratio(hits,hits+noise),recall=ratio(hits,hits+totals["misses"]),
                  false_per_hour=ratio(noise*3600,totals["covered_s"]),
                  coverage=ratio(totals["covered_s"],totals["total_s"]))
    if detection:
        totals["median_delay_s"] = median(times) if times else None
    else:
        totals.update(median_lead_s=median(times) if times else None,
                      median_after_setup_s=median(times)-30 if times else None)
    return totals


def evaluate():
    result = {}
    with TemporaryDirectory() as root:
        for split,seeds in SEEDS.items():
            digest = sha256()
            groups = {}
            for profile in PROFILES:
                counts = {}
                for seed in seeds:
                    rows = tape(profile,seed)
                    digest.update(json.dumps([profile,seed,rows]).encode())
                    for stage,events in observe(rows,Path(root)/f"{profile}-{seed}").items():
                        counts.setdefault(stage,[]).append(score(rows,events,stage=="detection"))
                groups[profile] = {k:summarize(v,k=="detection") for k,v in counts.items()}
            result[split] = dict(sha256=digest.hexdigest(),profiles=groups)
    return result


if __name__=="__main__":
    print(json.dumps(evaluate(),sort_keys=True))
