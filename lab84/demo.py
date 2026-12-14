"""Onboard an empty workspace and observe an actual timed wait on a local test semaphore."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
from time import monotonic, time

from ops84.policy import compile_policy, load, save
from ops84.stream import Monitor

DOCS = Path(__file__).resolve().parents[1]/"knowledge/cold-start"
NAMESPACE = "parcel/lab/route/dispatch"


def live_events():
    """Saturate only a private test resource. No database or network connection is opened."""
    pool = BoundedSemaphore(24)
    used = 0
    while pool.acquire(blocking=False):
        used += 1
    start = monotonic()
    try:
        acquired = pool.acquire(timeout=1.25)
        wait = (monotonic()-start)*1000
        yield dict(namespace=NAMESPACE, service="routing", version="v3", id="r-1", at=time(),
                   trace="delivery-1", db_used=used, db_wait_ms=round(wait, 2),
                   message="INFO acquired" if acquired else "ERROR DB_ACQUIRE_TIMEOUT")
        yield dict(namespace=NAMESPACE, service="portal", version="v2", id="p-1", at=time(),
                   trace="delivery-1", duration_ms=round(wait+3, 2), status=200 if acquired else 503,
                   message="INFO success" if acquired else "ERROR UPSTREAM_TIMEOUT")
    finally:
        for _ in range(used):
            pool.release()


def demo():
    with TemporaryDirectory() as directory:
        path = Path(directory)/"contract.json"
        ref = save(compile_policy([DOCS/"dispatch.md"], NAMESPACE), path)
        monitor = Monitor(load(path))
        results = [monitor.ingest(event) for event in live_events()]
        return dict(source="local_semaphore_demo", prior_events=0, contract=ref, first=results[0]["status"],
                    result=results[-1], authority=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--emit", action="store_true", help="Emit only new JSON lines for ops84 watch")
    if parser.parse_args().emit:
        for event in live_events():
            print(json.dumps(event), flush=True)
    else:
        print(json.dumps(demo(), indent=2, allow_nan=False))
