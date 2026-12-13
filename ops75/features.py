"""Minute-level features built solely from timely, bounded observations."""

from statistics import median
from math import isfinite

from .observations import visibility

NAMES = ("depth","age","worker_coverage","gateway_coverage","age_mad","velocity","acceleration",
         "drain_s","deadline_margin","depth_change","age_change","service_trend","demand_trend",
         *(f"{name}_{width}" for width in (60,300,900) for name in
           ("arrival_rate","completion_rate","net","service_s","late_share","error_rate","p95_ms")))


def _rates(valid):
    if not valid:
        return None,None
    elapsed=len(valid)*5
    return sum(r.arrivals for r in valid)/elapsed,sum(r.completions for r in valid)/elapsed


def features(rows):
    if len(rows)!=180:
        return None
    wq,worker=visibility(rows,"worker")
    gq,gateway=visibility(rows,"gateway")
    if wq=="unknown":
        return None
    last=worker[-1]
    ages=[r.age for r in worker[:-1]]
    center=median(ages)
    mad=max(1.,median(abs(a-center) for a in ages))
    data=dict(depth=last.depth,age=last.age,age_mad=(last.age-center)/mad,
              worker_coverage=len(worker)/180,gateway_coverage=len(gateway)/180)
    for width in (60,300,900):
        block=rows[-width//5:]
        quality,valid=visibility(block,"worker")
        if quality=="unknown":
            return None
        arrival,completion=_rates(valid)
        delays=[elapsed for r in valid for _,elapsed in r.finished]
        calls=[call for r in block if r.calls for call in r.calls] if gq!="unknown" else []
        latency=sorted(ms for code,ms in calls if 200<=code<300)
        data.update({f"arrival_rate_{width}":arrival,f"completion_rate_{width}":completion,
                     f"net_{width}":arrival-completion,
                     f"service_s_{width}":median(delays) if delays else None,
                     f"late_share_{width}":sum(v>120 for v in delays)/len(delays) if delays else None,
                     f"error_rate_{width}":1-len(latency)/len(calls) if calls else None,
                     f"p95_ms_{width}":latency[(95*len(latency)-1)//100] if latency else None})
    minute=[r for r in rows[-12:] if r.worker]
    past=[r for r in rows[-24:-12] if r.worker]
    velocity=(last.depth-minute[0].depth)/(last.end-minute[0].end)
    prior=((past[-1].depth-past[0].depth)/(past[-1].end-past[0].end)) if len(past)>=8 else None
    data.update(velocity=velocity,acceleration=(velocity-prior)/60 if prior is not None else None,
                drain_s=last.depth/max(.01,data["completion_rate_300"]),
                deadline_margin=120-last.age,depth_change=last.depth-minute[0].depth,
                age_change=last.age-minute[0].age,demand_trend=data["arrival_rate_60"]-data["arrival_rate_300"],
                service_trend=(data["service_s_60"]-data["service_s_300"]
                               if None not in (data["service_s_60"],data["service_s_300"]) else None))
    if any(v is not None and not isfinite(v) for v in data.values()):
        return None
    return {name:data[name] for name in NAMES}


def snapshots(rows):
    return [dict(tick=rows[i-1].end,features=features(rows[i-180:i])) for i in range(180,len(rows)+1,12)]
