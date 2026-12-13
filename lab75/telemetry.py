"""Adapter from completed virtual shop transitions to the V7.5 observation contract."""

from bisect import bisect_left
from collections import Counter

from ops75.observations import Bin, STEP, project


def collect(run):
    # The primary is a single FIFO worker; no intervention tapes enter this adapter.
    if any(b<a for a,b in zip(run.finishes,run.finishes[1:])):
        raise ValueError("Expected the passive FIFO")
    old_i=old_j=old_call=0
    rows=[]
    for end in range(STEP,run.end+1,STEP):
        i=bisect_left(run.arrivals,end)
        j=bisect_left(run.finishes,end)
        k=bisect_left(run.attempts,(end,))
        calls=tuple((status,duration) for _,status,duration in run.attempts[old_call:k])
        finished=tuple((run.finishes[n],run.finishes[n]-run.arrivals[n]) for n in range(old_j,j))
        rows.append(Bin(end,calls,i-j,end-run.arrivals[j] if i>j else 0.,i-old_i,j-old_j,finished))
        old_i,old_j,old_call=i,j,k
    return rows


def deliver(rows,recipe,stress):
    received=[]
    counts=Counter()
    survivors=0
    for n,row in enumerate(rows,1):
        if stress and (n%10==0 or 2100<=row.end-STEP<2280):
            counts["dropped"]+=1
            continue
        survivors+=1
        if recipe.gap(row.end-STEP):
            counts["worker_gap"]+=1
            row=Bin(row.end,row.calls)
        delay=45 if stress and survivors%7==0 else 0
        counts["delayed"]+=int(delay>0)
        received.append((row.end+delay,row))
        if stress and survivors%11==0:
            received.append((row.end+delay,row))
            counts["duplicates"]+=1
    end=rows[-1].end
    return project(received,end,end),dict(counts)
