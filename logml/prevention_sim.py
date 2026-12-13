"""Single-worker simulation with independent, immutable arrival and service tapes."""

import hashlib
from collections import deque
from dataclasses import asdict, dataclass, field
from itertools import product
from random import Random

from .v6_evidence import fingerprint
from .worker_sim import CAPACITIES, FAMILIES, INTENSITIES, HEARTBEAT, RUN_SECONDS, WORK_PER_JOB, NORMAL_CAPACITY
from .worker_truth import Transition, observe_stalls

SIZES = dict(train=10, calibration=5, policy=6, test=8, shift=10)


@dataclass(frozen=True)
class Spec:
    split: str
    family: str
    intensity: float
    capacity: str
    repetition: int
    seed: int


def specs(intervention=False):
    groups = {"primary": 10, "shift": 10} if intervention else SIZES
    seed = 220000 if intervention else 120000
    for split, count in sorted(groups.items()):
        families = ("double_burst",) if split == "shift" else FAMILIES[:-1]
        for profile in product(sorted(families), sorted(INTENSITIES), sorted(CAPACITIES), range(count)):
            yield Spec(split, *profile, seed)
            seed += 1


@dataclass(frozen=True)
class WorkloadTape:
    arrivals: tuple[int, ...]  # Arrival seconds. Index + 1 is the FIFO job ID.
    service: bytes
    reserve_available: bool

    @property
    def digest(self):
        return fingerprint([self.arrivals, self.service.hex(), self.reserve_available])


def make_tape(spec, *, v5_pilot=False):
    def stream(name):
        return Random(int(hashlib.sha256(f"{spec.seed}:{name}".encode()).hexdigest(), 16))

    rng = stream("arrivals")
    capacity = stream("capacity")
    demand = stream("demand").randint(1800, 3600)
    start = capacity.randint(1800, 3600)
    prep = capacity.randint(120, 420)
    ranges = {"normal": (0, 0, 48), "brief": (60, 100, 6), "prolonged": (220, 340, 1),
              "interrupted": (180, 300, 0)}
    low, high, reduced = ranges[spec.capacity]
    duration = capacity.randint(low, high)
    if v5_pilot:
        rng = Random(spec.seed)
        start = demand = rng.randint(2100, 2550)
        duration, prep = {"normal": (0, 0), "brief": (80, 180), "prolonged": (260, 240),
                          "interrupted": (220, 300)}[spec.capacity]
    arrivals = []
    rates = bytearray([NORMAL_CAPACITY]) * (RUN_SECONDS + 1)
    if duration:
        for first, length, value in ((start-prep, prep, 5), (start, duration, reduced),
                                     (start+duration, 180, 12)):
            rates[first:first+length] = bytes([value]) * length
    for second in range(1, RUN_SECONDS+1):
        t = second - demand
        p = spec.intensity
        if spec.family == "burst" and -350 <= t < -230:
            p += .24
        elif spec.family == "ramp" and -660 <= t < 360:
            p += .23 * (t + 660) / 1020
        elif spec.family == "double_burst":
            p += .20 if -470 <= t < -310 else .26 if 85 <= t < 270 else 0
        if rng.random() < p:
            arrivals.append(second)
    return WorkloadTape(tuple(arrivals), bytes(rates), stream("reserve").randrange(10) != 0)


def manifest(intervention=False):
    return [dict(**asdict(spec), tape=make_tape(spec).digest) for spec in specs(intervention)]


@dataclass
class WorkerState:
    instance: str
    queue: deque = field(default_factory=deque)
    progress: int = 0
    admitted: int = 0
    completions: dict = field(default_factory=dict)
    logs: list = field(default_factory=list)
    transitions: list = field(default_factory=list)
    arrivals_interval: int = 0
    completed_interval: int = 0
    retries: int = 0
    work: int = 0

    def step(self, tape, t, reserve=False):
        if t != len(self.transitions):
            raise ValueError("Out of order worker transition")
        ack = ()
        if self.admitted < len(tape.arrivals) and tape.arrivals[self.admitted] == t:
            self.admitted += 1
            self.arrivals_interval += 1
            self.queue.append((self.admitted, t))
        if self.queue:
            capacity = tape.service[t] + (12 if reserve and tape.reserve_available else 0)
            self.retries += int(capacity <= 5 and t % 15 == 0)
            self.progress += capacity
            self.work += capacity
            if self.progress >= WORK_PER_JOB:
                job, _ = self.queue.popleft()
                self.completions[job] = t
                ack = (job,)
                self.completed_interval += 1
                self.progress -= WORK_PER_JOB
                if not self.queue:
                    self.work -= self.progress
                    self.progress = 0
        if self.admitted != len(self.completions) + len(self.queue):
            raise ValueError("Job conservation failed")
        self.transitions.append(Transition(t, len(self.queue), ack))
        if t % HEARTBEAT == 0:
            self.logs.append(dict(run_id=self.instance, instance_id="worker-1", event_id=f"{t:04d}",
                                  event_time=t, ingested_at=t, arrivals=self.arrivals_interval,
                                  completions=self.completed_interval, retry_count=self.retries,
                                  queue_depth=len(self.queue), oldest_wait_s=t-self.queue[0][1] if self.queue else 0))
            self.arrivals_interval = self.completed_interval = self.retries = 0

    def truth(self):
        return observe_stalls(self.transitions, start=0, end=len(self.transitions)-1)


def run_passive(tape):
    state = WorkerState(tape.digest[:20])
    for t in range(len(tape.service)):
        state.step(tape, t)
    return state
