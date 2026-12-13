"""Five-second telemetry summaries. Each bin describes [end-5,end)."""

from dataclasses import dataclass
from math import ceil

STEP = 5


@dataclass(frozen=True,slots=True)
class Bin:
    end: int
    calls: tuple | None = None  # observed (status, duration_ms) pairs
    depth: int | None = None
    age: float | None = None
    arrivals: int | None = None
    completions: int | None = None
    finished: tuple = ()  # (completion time, elapsed seconds), completed jobs only

    @property
    def worker(self):
        return None not in (self.depth,self.age,self.arrivals,self.completions)


def quality(count,expected,age):
    if age is None or not 0<=age<=10 or count<ceil(.6*expected):
        return "unknown"
    return "full" if count>=ceil(.9*expected) else "partial"


def project(deliveries,tick,width=900):
    """Earliest delivery wins. Reports arriving after their period are historical.

    Never backfill old samples into a later prediction. Missing bins are explicit.
    """
    if tick%STEP or width%STEP or width<=0:
        raise ValueError("Unaligned decision")
    found = {}
    for available,row in deliveries:
        if row.end%STEP or not tick-width<row.end<=tick or available>row.end or available<row.end-STEP:
            continue
        if row.end not in found or found[row.end][0]>available:
            found[row.end] = (available,row)
    return [found[t][1] if t in found else Bin(t) for t in range(tick-width+STEP,tick+1,STEP)]


def visibility(rows,source):
    valid = [b for b in rows if (b.worker if source=="worker" else b.calls is not None)]
    age = rows[-1].end-valid[-1].end+STEP if valid else None
    return quality(len(valid),len(rows),age),valid
