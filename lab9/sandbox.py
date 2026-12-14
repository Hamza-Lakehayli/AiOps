"""A disposable FIFO laboratory. No host, executable, payload or target is user-supplied."""

from collections import deque
from hashlib import sha256
from threading import Event, RLock, Thread
from time import monotonic, time
from uuid import uuid4

from ops9.policy import Pressure, project

TTL = 180
LEASE = 12
SETUP = .5
JOB_SECONDS = .16
DEADLINE = 10
JOBS = 100
SCENARIOS = {"pressure","stall","benign"}
RUNNING = {"preparing","active","verifying"}


def task(key):
    """Fixed, deterministic work product; no arbitrary code or input."""
    return sha256(f"lab9:receipt:{key}".encode()).hexdigest()


class Witness:
    """Independent per-key completion ledger, separate from queue lengths."""
    def __init__(self, count):
        self.expected = {k:task(k) for k in range(count)}
        self.events = {"passive":{}, "trial":{}}
        self.invalid = False

    def receive(self, lane, key, digest, elapsed):
        if key in self.events[lane] or self.expected.get(key)!=digest or elapsed<0:
            self.invalid = True
            return
        self.events[lane][key] = elapsed

    def verify(self, deadline):
        result = {}
        for lane,events in self.events.items():
            result[lane] = dict(completed=len(events),late=sum(t>deadline for t in events.values()),
                                finish_s=round(max(events.values(),default=0),3))
        valid = not self.invalid and all(set(events)==self.expected.keys() for events in self.events.values())
        return dict(**result,verified=valid,accepted=len(self.expected),
                    saved=result["passive"]["late"]-result["trial"]["late"] if valid else None)


class Sandbox:
    """One transaction at a time in an explicit lab process. The default console has none."""
    def __init__(self):
        self.lock = RLock()
        self.shutdown = Event()
        self.cancel = Event()
        self.thread = None
        self.current = None
        self.history = deque(maxlen=20)
        self.last = monotonic()

    def _event(self, state, reason):
        item = self.current
        item["state"] = state
        item["timeline"].append(dict(at=time(),state=state,reason=reason))

    def _fresh(self):
        now = monotonic()
        if self.current and self.current["state"]=="pending" and (now>=self.expires or now<self.last):
            self._event("expired","approval_timeout")
        self.last = now

    def propose(self, scenario):
        if scenario not in SCENARIOS:
            raise ValueError("Scénario inconnu.")
        with self.lock:
            self._fresh()
            if self.shutdown.is_set() or self.current and self.current["state"] in RUNNING|{"pending"}:
                raise ValueError("Un essai est déjà en cours.")
            if self.current:
                self.history.appendleft(self.current)
            count = 18 if scenario=="benign" else JOBS
            # Fixed batch offered at release. Rates are calibrated, not a claim about a customer.
            self.witness = Witness(count)
            self.queues = {lane:deque(range(count)) for lane in ("passive","trial")}
            self.cancel = Event()
            self.expires = monotonic()+TTL
            self.current = dict(id=uuid4().hex,scenario=scenario,owner="Opérateur local",
                                target="lab9/fifo",created=time(),expires=time()+TTL,workers=1,
                                deadline_s=DEADLINE,setup_s=SETUP,lease_s=LEASE,cost_s=0,
                                count=count,service_ms=JOB_SECONDS*1000,claims=0,reserve_done=0,
                                timeline=[],authority=False,lab_only=True)
            point = Pressure(count,0,0,1/JOB_SECONDS)
            remaining = project(point,DEADLINE-SETUP,1/JOB_SECONDS,DEADLINE)
            passive = max(0,count-int(DEADLINE/JOB_SECONDS))
            assisted = max(0,passive-int((DEADLINE-SETUP)/JOB_SECONDS))
            self.current.update(projected_passive=passive,projected_trial=assisted,
                                band=remaining["band"],decision=None)
            self._event("pending" if passive else "abstained","deadline_risk" if passive else "no_benefit")
            return self.snapshot()

    def decide(self, uid, decision):
        with self.lock:
            self._fresh()
            row = self.current
            if not row or row["id"]!=uid or self.shutdown.is_set():
                raise ValueError("Essai introuvable.")
            if decision=="stop":
                if row["state"] not in ("preparing","active") or row["decision"]!="approved":
                    raise ValueError("Aucune réserve active.")
                self._release("operator_stop")
            elif decision in ("approved","declined") and row["state"]=="pending":
                row["decision"] = decision
                if decision=="declined":
                    self._event("declined","human_refusal")
                else:
                    self.started = monotonic()
                    self._event("preparing","human_approval")
                    self.thread = Thread(target=self._run,daemon=True)
                    self.thread.start()
            else:
                raise ValueError("Décision déjà prise ou proposition expirée.")
            return self.snapshot()

    def _release(self, reason):
        if self.cancel.is_set():
            return
        self.cancel.set()
        row = self.current
        if row["state"]=="active":
            row["cost_s"] = round(min(LEASE,max(0,monotonic()-self.activation)),3)
        row["rollback"] = reason
        self._event("verifying",reason)

    def _worker(self, lane, reserve=False):
        while not self.shutdown.is_set():
            with self.lock:
                if reserve and (self.cancel.is_set() or monotonic()>=self.until):
                    return
                if not self.queues[lane]:
                    return
                key = self.queues[lane].popleft()
                if reserve:
                    self.current["claims"] += 1
            # Already claimed jobs finish once. No new reserve claims after release.
            if self.shutdown.wait(JOB_SECONDS):
                return
            with self.lock:
                self.witness.receive(lane,key,task(key),monotonic()-self.started)
                if reserve:
                    self.current["reserve_done"] += 1

    def _run(self):
        workers = []
        try:
            for lane in ("passive","trial"):
                worker = Thread(target=self._worker,args=(lane,),daemon=True)
                workers.append(worker)
                worker.start()
            self.cancel.wait(SETUP)
            with self.lock:
                if not self.cancel.is_set() and not self.shutdown.is_set():
                    self.activation = monotonic()
                    self.until = self.activation+LEASE
                    self._event("active","standby_started")
                    if self.current["scenario"]!="stall":
                        worker = Thread(target=self._worker,args=("trial",True),daemon=True)
                        workers.append(worker)
                        worker.start()
            drained = 0
            while not self.cancel.wait(.2):
                with self.lock:
                    row = self.current
                    now = monotonic()
                    witness = self.witness.events
                    drained = drained+1 if len(witness["trial"])==row["count"] else 0
                    if self.shutdown.is_set():
                        self._release("shutdown")
                    elif self.witness.invalid or len(witness["trial"])+2<len(witness["passive"]):
                        self._release("degradation")
                    elif now>=self.until:
                        self._release("lease_expired")
                    elif now-self.activation>=1.5 and row["reserve_done"]==0:
                        self._release("no_progress")
                    elif drained>=3:
                        self._release("drained")
            for worker in workers:
                worker.join()
            with self.lock:
                report = self.witness.verify(DEADLINE)
                self.current["outcome"] = report
                if not report["verified"]:
                    self._event("failed","receipt_mismatch")
                elif self.current["rollback"] in ("drained","lease_expired") and report["saved"]>0:
                    self._event("verified","fewer_late_jobs")
                else:
                    self._event("rolled_back","baseline_restored")
        except Exception:
            with self.lock:
                self.shutdown.set()
                self._release("shutdown")
                self._event("failed","worker_error")

    def snapshot(self):
        with self.lock:
            self._fresh()
            view = None
            if self.current:
                view = dict(self.current,timeline=list(self.current["timeline"]),
                            progress={k:len(v) for k,v in self.witness.events.items()})
                if view["state"]=="active":
                    view["cost_s"] = round(min(LEASE,monotonic()-self.activation),2)
            return dict(current=view,history=list(self.history),lab_only=True,authority=False)

    def close(self):
        with self.lock:
            self.shutdown.set()
            if self.current and self.current["state"] in RUNNING:
                self._release("shutdown")
            elif self.current and self.current["state"]=="pending":
                self._event("expired","shutdown")
        if self.thread:
            self.thread.join(2)
