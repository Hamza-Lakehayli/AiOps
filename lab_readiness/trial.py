"""Deterministic FIFO-1 comparison; wall-clock smoke uses a separate lab."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory

from lab9.sandbox import Sandbox
from .controller import Controller
from .worker import Queue
from .workloads import PROFILES, END, TEST, checksum, offers, verify, visible


REPORT = Path("docs/evidence/fifo-readiness.json")
ARMS = ("passive","reactive","feedback","candidate")


def simulate(jobs,arm,delay,impaired,unavailable,home):
    c = Controller(home,arm)
    q = Queue()
    index = 0

    def advance(t):
        nonlocal index
        first = index
        while index<len(jobs) and jobs[index].at<=t:
            index += 1
        q.advance(t,jobs[first:index])

    for t in range(5,END+len(jobs)+6,5):
        if c.state=="active" and c.until<=t:
            # All offers are fractional. Stop before dispatching an exact-boundary completion.
            advance(c.until-1e-7)
            q.active=False
            c.stop(c.until,"expired")
        advance(t)
        p = q.window(t)
        c.observe(t,p if visible(t,impaired) else None)
        if c.state=="offered" and t-c.offer[-1]>=delay:
            c.decide(c.offer,t,True)
        q.active = c.state=="active" and not unavailable
        q.claim(t)
        if t>=END and not q.waiting and not q.running:
            break
    c.stop(t,"shutdown")
    outcome = verify(jobs,q.receipts)
    c.timeline.append(("verified",t))
    c.timeline.append(("late" if outcome["episode"] else "on_time",t))
    # A second pass checks exact timings and completed keys, independent of queue counters.
    late = sum(at>jobs[key].at+90 for key,at,_ in q.receipts)
    if outcome["late"]!=late or index!=len(jobs):
        raise ValueError("receipt disagreement")
    start = c.activation
    return dict(**outcome,offer=c.offer[-1] if c.offer else None,approval=c.approval,start=start,
                detected=c.detected,withdrawal=c.reason,failed=start is not None and not q.reserve_done,
                unauthorized=start is not None and (c.approval is None or start<c.approval+30 or not c.offer),
                cost=(30 if c.approval is not None else 0)+(c.withdrawal-start if start is not None else 0))


def interval(values):
    rng = Random(731)
    if not values:
        return None
    means = sorted(sum(rng.choices(values,k=len(values)))/len(values) for _ in range(1000))
    return [round(means[i],3) for i in (24,974)]


def aggregate(pairs):
    def mid(field):
        values = [r[field] for _,r in pairs if r[field] is not None]
        return round(median(values),3) if values else None
    leads = [b["first_late"]-r["approval"]-30 for b,r in pairs if b["episode"] and r["approval"] is not None]
    return dict(n=len(pairs),completed=sum(r["completed"] for _,r in pairs),
                late=sum(r["late"] for _,r in pairs),episodes=sum(r["episode"] for _,r in pairs),
                prevented=sum(b["episode"] and not r["episode"] for b,r in pairs),
                added=sum(not b["episode"] and r["episode"] for b,r in pairs),
                extra_late=sum(max(0,r["late"]-b["late"]) for b,r in pairs),
                nonstarts=sum(r["start"] is None for _,r in pairs),
                failed=sum(r["failed"] for _,r in pairs),unauthorized=sum(r["unauthorized"] for _,r in pairs),
                unnecessary=sum(not b["episode"] and r["start"] is not None for b,r in pairs),
                recurrences=sum(r["recurrences"] for _,r in pairs),cost_s=sum(r["cost"] for _,r in pairs),
                offer_s=mid("offer"),approval_s=mid("approval"),activation_s=mid("start"),
                detection_s=mid("detected"),first_late_s=mid("first_late"),
                lead_after_setup_s=round(median(leads),3) if leads else None,
                withdrawals=dict(Counter(r["withdrawal"] for _,r in pairs)),
                saved_ci=interval([b["late"]-r["late"] for b,r in pairs]))


def verdict(rows,ci,complete):
    expected = {(profile,delay,impaired) for profile in PROFILES for delay in (0,15,45) for impaired in (False,True)}
    actual = {(r["profile"],r["delay"],r["impaired"]) for r in rows}
    if not complete or not ci or ci[0]<=0 or actual!=expected or len(rows)!=len(expected):
        return "hold"
    for row in rows:
        c = row["candidate"]
        if (c["n"]!=len(TEST) or c["added"] or c["unauthorized"]
                or row["profile"]=="normal" and c["nonstarts"]!=c["n"]):
            return "hold"
    for impaired in (False,True):
        subset = [r for r in rows if r["impaired"]==impaired and r["delay"]==15]
        for metric in ("late","unnecessary"):
            if sum(r["candidate"][metric]-r["feedback"][metric] for r in subset)>0:
                return "hold"
    return "candidate_for_independent_trial"


def evaluate():
    groups = []
    saved = Counter()
    digest = sha256()
    for profile in PROFILES:
        tapes = {seed:offers(profile,seed) for seed in TEST}
        for jobs in tapes.values():
            digest.update(checksum(jobs).encode())
        for impaired in (False,True):
            for delay in (0,15,45):
                pairs = {arm:[] for arm in ARMS}
                for seed,jobs in tapes.items():
                    with TemporaryDirectory() as tmp:
                        arms = {a:simulate(jobs,a,delay,impaired,profile=="stall",Path(tmp)) for a in ARMS}
                    for arm,score in arms.items():
                        pairs[arm].append((arms["passive"],score))
                    if delay==15 and not impaired and profile in ("sustained","ramp"):
                        saved[seed] += arms["passive"]["late"]-arms["candidate"]["late"]
                groups.append(dict(profile=profile,impaired=impaired,delay=delay,
                                   **{arm:aggregate(p) for arm,p in pairs.items()}))
    ci = interval([v/2 for v in saved.values()])
    return dict(protocol="FIFO-1",inputs=digest.hexdigest(),groups=groups,combined_ci=ci,
                verdict=verdict(groups,ci,len(saved)==len(TEST)),authority=False)


def smoke():
    for profile in ("benign","pressure","stall"):
        lab = Sandbox()
        try:
            item = lab.propose(profile)["current"]
            if profile=="benign":
                if item["state"]!="abstained":
                    raise ValueError("normal start")
            else:
                lab.decide(item["id"],"approved")
                lab.thread.join(45)
                item = lab.snapshot()["current"]
                if not item["outcome"]["verified"] or profile=="stall" and item["rollback"]!="no_progress":
                    raise ValueError("mechanics failed")
            print(profile,item["state"],item.get("rollback"),item.get("cost_s"),item.get("outcome"))
        finally:
            lab.close()


def check(expected,actual):
    if expected!=actual:
        raise ValueError("FIFO-1 aggregate mismatch")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for name in ("verify","publish","smoke"):
        modes.add_argument("--"+name,action="store_true")
    args = parser.parse_args()
    if args.smoke:
        smoke()
    else:
        report = evaluate()
        if args.publish:
            with REPORT.open("x",encoding="utf8",newline="\n") as stream:
                json.dump(report,stream,indent=2,sort_keys=True)
                stream.write("\n")
        else:
            check(json.loads(REPORT.read_text(encoding="utf8")),report)
        print(report["inputs"],len(report["groups"]),report["combined_ci"],report["verdict"])
