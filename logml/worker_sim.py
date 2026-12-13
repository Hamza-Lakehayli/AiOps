"""Generate repeatable FIFO workloads, with observations separate from truth."""

import json
from collections import deque
from contextlib import ExitStack
from itertools import product
from pathlib import Path
from random import Random

from .worker_truth import Transition, observe_stalls

RUN_SECONDS = 90 * 60
HEARTBEAT = 30
FAMILIES = ("constant", "burst", "ramp", "double_burst")
INTENSITIES = (0.045, 0.085, 0.13)
CAPACITIES = ("normal", "brief", "prolonged", "interrupted")
NORMAL_CAPACITY = 48
WORK_PER_JOB = 160
SCHEMA_VERSION = 1
SPLITS = ("train", "calibration", "policy", "test", "generalization")


def workload_specs():
    for family, intensity, capacity, repeat in product(FAMILIES, INTENSITIES, CAPACITIES, range(20)):
        seed = (82000 if family == "double_burst" else 41000) + repeat
        split = ("generalization" if family == "double_burst" else "train" if repeat < 10 else
                 "calibration" if repeat < 14 else "policy" if repeat < 17 else "test")
        yield dict(family=family, intensity=intensity, capacity=capacity, repeat=repeat, seed=seed, split=split)


def simulate_run(family, intensity, capacity, seed):
    """Return the manifest entry, heartbeats, and independent queue transitions."""
    if family not in FAMILIES or capacity not in CAPACITIES or not 0 <= intensity <= 0.7:
        raise ValueError("Unknown worker workload profile")
    rng = Random(seed)
    start = rng.randint(2100, 2550)
    duration, reduced, preparation = {
        "normal": (0, NORMAL_CAPACITY, 0), "brief": (80, 6, 180),
        "prolonged": (260, 1, 240), "interrupted": (220, 0, 300),
    }[capacity]
    arrival_profiles = {
        "constant": [],
        "burst": [(start - 350, start - 230, 0.24, 0.24)],
        "ramp": [(start - 660, start + 360, 0.0, 0.23)],
        "double_burst": [(start - 470, start - 310, 0.20, 0.20), (start + 85, start + 270, 0.26, 0.26)],
    }
    arrival_changes = arrival_profiles[family]
    phases = [(start - preparation, start, 5), (start, start + duration, reduced),
              (start + duration, start + duration + 180, 12)] if duration else []
    run_id = f"{family}-{intensity:.3f}-{capacity}-{seed}"
    instance_id = "worker-1"
    queue = deque()
    progress = 0
    next_job = 0
    logs = []
    transitions = []
    arrivals = completions = retries = 0
    for time in range(RUN_SECONDS + 1):
        acknowledged = ()
        if time:
            arrival_probability = intensity
            for first, last, low, high in arrival_changes:
                if first <= time < last:
                    arrival_probability += low + (high - low) * (time - first) / (last - first)
            if rng.random() < arrival_probability:
                next_job += 1
                queue.append((next_job, time))
                arrivals += 1
            service = next((rate for first, last, rate in phases if first <= time < last), NORMAL_CAPACITY)
            if queue:
                if service <= 5 and time % 15 == 0:
                    retries += 1
                progress += service
                if progress >= WORK_PER_JOB:
                    acknowledged = (queue.popleft()[0],)
                    completions += 1
                    progress = progress - WORK_PER_JOB if queue else 0
        transitions.append(Transition(time, len(queue), acknowledged))
        if time % HEARTBEAT == 0:
            logs.append(dict(run_id=run_id, instance_id=instance_id, event_id=f"{time:04d}", event_time=time,
                             ingested_at=time, arrivals=arrivals, completions=completions, retry_count=retries,
                             queue_depth=len(queue), oldest_wait_s=time - queue[0][1] if queue else 0))
            arrivals = completions = retries = 0
    manifest = dict(run_id=run_id, instance_id=instance_id, seed=seed, family=family, intensity=intensity,
                    capacity=capacity, arrival_changes=arrival_changes, service_phases=phases,
                    perturbation_start=start, perturbation_duration=duration, observed_from=0,
                    observed_until=RUN_SECONDS)
    return manifest, logs, transitions


def build_corpus(directory):
    """Write stable JSONL inputs and references plus a manifest fixed before scoring."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    runs = []
    with ExitStack() as stack:
        files = {}
        for split in SPLITS:
            folder = directory / split
            folder.mkdir()
            files[split] = [stack.enter_context((folder / name).open("w", encoding="utf-8", newline="\n"))
                            for name in ("logs.jsonl", "truth.jsonl")]
        for spec in workload_specs():
            run, logs, transitions = simulate_run(**{key: spec[key] for key in
                                                  ("family", "intensity", "capacity", "seed")})
            runs.append({**spec, **run})
            bounds = dict(start=run["observed_from"], end=run["observed_until"])
            truth = observe_stalls(transitions, **bounds)
            observations, references = files[spec["split"]]
            references.write(json.dumps(dict(run_id=run["run_id"], instance_id=run["instance_id"], **truth)) + "\n")
            observations.writelines(json.dumps(log) + "\n" for log in logs)
    manifest = dict(version=SCHEMA_VERSION, heartbeat_seconds=HEARTBEAT, duration_seconds=RUN_SECONDS,
                    normal_capacity=NORMAL_CAPACITY, work_per_job=WORK_PER_JOB, runs=runs)
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
