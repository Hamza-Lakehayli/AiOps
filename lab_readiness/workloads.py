"""FIFO-1: immutable inputs and receipt-only scoring."""

from dataclasses import dataclass
from hashlib import sha256
from random import Random

PROFILES = ("normal","sustained","ramp","burst","clearing","stall")
DEV = range(2100,2110)
TEST = range(3100,3130)
DEADLINE = 90
END = 720


@dataclass(frozen=True)
class Job:
    key: int
    at: float


def offers(profile,seed):
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    rng = Random(seed)
    jobs,carry = [],0
    for t in range(END):
        elapsed = t-120
        # Hundredths of a job: no cumulative floating point rounding.
        rate = 60
        if 0<=elapsed<240:
            if profile in ("sustained","stall"):
                rate = 160
            elif profile=="ramp":
                rate = 60+min(elapsed,120)
            elif profile=="burst" and elapsed<20:
                rate = 180
            elif profile=="clearing" and elapsed<90:
                rate = 140
        count,carry = divmod(carry+rate,100)
        for i in range(count):
            jobs.append(Job(len(jobs),round(t+(i+.5)/count+rng.uniform(-.1,.1),6)))
    return tuple(jobs)


def checksum(jobs):
    return sha256("".join(f"{j.key}:{j.at:.6f}\n" for j in jobs).encode()).hexdigest()


def visible(t,impaired):
    return not impaired or not 175<=t<=210


def verify(jobs,receipts):
    accepted = {j.key:j.at for j in jobs}
    seen,late = set(),[]
    if len(accepted)!=len(jobs):
        raise ValueError("duplicate offer")
    for key,at,digest in receipts:
        if (key in seen or key not in accepted or not accepted[key]+1<=at<END+len(jobs)+1
                or digest!=sha256(f"lab9:receipt:{key}".encode()).hexdigest()):
            raise ValueError("invalid receipt")
        seen.add(key)
        if at-accepted[key]>DEADLINE:
            late.append(at)
    if seen!=accepted.keys():
        raise ValueError("missing receipt")
    times = sorted(late)
    return dict(accepted=len(jobs),completed=len(seen),late=len(times),episode=bool(times),
                first_late=times[0] if times else None,
                recurrences=sum(5<b-a<=120 for a,b in zip(times,times[1:])))
