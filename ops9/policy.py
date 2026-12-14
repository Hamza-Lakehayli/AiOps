"""Read-only queue plans. No application client or control capability."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Pressure:
    depth: int
    age: float
    arrivals: float
    throughput: float

    @property
    def band(self):
        growth = self.arrivals-self.throughput
        return "severe" if growth>=1 else "growing" if growth>=.35 else "moderate"


def project(point, duration, capacity, deadline):
    """Constant-rate fluid comparison, not a promise of future demand."""
    if (not isinstance(point,Pressure) or type(point.depth) is not int or point.depth<0
            or not all(type(v) in (int,float) and isfinite(v) and v>=0 for v in
                       (point.age,point.arrivals,point.throughput,duration,capacity,deadline))
            or min(duration,capacity,deadline,point.throughput)<=0):
        return None
    change = point.arrivals-point.throughput
    passive = max(0,point.depth+duration*change)
    assisted = max(0,passive-duration*capacity)
    return dict(passive_depth=round(passive,2),assisted_depth=round(assisted,2),
                deadline_s=deadline,worker_seconds=duration,band=point.band,
                admissible=point.depth>0 and point.age<deadline and assisted<passive,
                authority=False)


def signal(point):
    """A sustained growth candidate from published observations alone."""
    return (point.depth>=25 and point.age>=15 and point.arrivals>point.throughput+.15
            and point.throughput>0)


def select(model, point):
    """Never use fault names, reserve availability or operator approvals as features."""
    row = model.get(point.band)
    if not row or row["pairs"]<8 or row["choice"] not in ("fixed","delayed","staged","feedback"):
        return "passive"
    return row["choice"]
