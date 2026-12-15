"""Bounded, read-only trend estimate; never issues a recommendation."""

from math import isfinite
from statistics import median

from ops86.agent import covered
from ops86.predictions import breached


SETUP = 30


def estimate(points,limit,now,comparator=">="):
    def report(state,**facts):
        return dict(state=state,setup_s=SETUP,authority=False,**facts)

    if not isfinite(limit) or limit<=0:
        return report("invalid")
    unique = {}
    for t,v in points:
        if not isfinite(t) or not isfinite(v) or v<0 or t>now:
            return report("invalid")
        if t<now-60:
            continue
        if t in unique and unique[t]!=v:
            return report("ambiguous")
        unique[t] = v
    values = sorted(unique.items())
    if not values or now-values[-1][0]>10:
        return report("stale")
    last,value = values[-1]
    if breached(value,limit,comparator):
        return report("reached")
    if not covered(values,now):
        return report("gap" if any(b[0]-a[0]>10 for a,b in zip(values,values[1:])) else "insufficient")
    # Three independent ten-second windows, with equal weight per time
    # bucket even when requests arrive in bursts.
    bins = [[] for _ in range(3)]
    for t,v in values:
        age = last-t
        if age<30:
            bins[2-int(age//10)].append((t,v))
    if any(len(b)<3 for b in bins):
        return report("insufficient")
    centers = [(median(t for t,_ in b),median(v for _,v in b)) for b in bins]
    slopes = [(v-u)/(b-a) for i,(a,u) in enumerate(centers) for b,v in centers[i+1:]]
    slope = median(slopes)
    if slope<=0 or min(slopes)<=0 or value<centers[-1][1]:
        return report("reversal")
    if min(slopes)<.4*max(slopes):
        return report("change")
    residuals = [abs(v-centers[-1][1]-slope*(t-centers[-1][0])) for b in bins for t,v in b]
    if slope*10<=max(2*median(residuals),.015*limit):
        return report("noise")
    eta = (limit-value)/slope-(now-last)
    if eta<=0 or eta>180:
        return report("outside")
    return report("margin" if eta>SETUP else "late",eta_s=round(eta,2),
                  margin_s=round(eta-SETUP,2),slope=round(slope,6),at=last)
