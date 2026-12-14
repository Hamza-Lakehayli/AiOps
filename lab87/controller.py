"""Private Docker-only injector, serialized HTTP client and independent SQL observer."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from random import Random
from time import monotonic, sleep, time_ns
from urllib.request import urlopen

SEED = 8_700_000


def schedule():
    cases = ["lock", "slow", "brief", "normal"]*6
    Random(SEED).shuffle(cases)
    return cases


def request():
    start = time_ns()
    with urlopen("http://api:3000/products", timeout=3) as response:
        if response.status != 200 or json.load(response) != [{"id":17}]:
            raise ValueError("Unexpected response")
    return dict(start=start, end=time_ns(), status=200, matched=True)


def observe(db):
    # Only the reader used by the stock PostgREST container can be the waiting client.
    age, = db.execute("""
        SELECT COALESCE(MAX(EXTRACT(epoch FROM clock_timestamp()-l.waitstart)*1000),0)
        FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid
        WHERE NOT l.granted AND l.relation='public.items'::regclass AND a.usename='reader'
          AND a.datname=current_database() AND cardinality(pg_blocking_pids(l.pid))>0
    """).fetchone()
    return round(float(age), 3)


def trial(control, observer, pool, fault, i):
    wait = .45 if fault == "lock" and i < 3 else .1 if fault == "brief" and not i else 0
    control.execute("UPDATE public.timing SET delay_s=%s", (.45 if fault == "slow" and i < 3 else 0.,))
    if wait:
        control.execute("BEGIN")
        control.execute("LOCK TABLE public.items IN ACCESS EXCLUSIVE MODE")
    try:
        issued = monotonic()
        pending = pool.submit(request)
        # Observe at a fixed offset on every request, independent of the treatment.
        if wait and wait < .25:
            sleep(max(0, issued+wait-monotonic()))
            control.execute("ROLLBACK")
            wait = 0
        sleep(max(0, issued+.25-monotonic()))
        sampled = time_ns()
        measured = observe(observer)
        if wait:
            sleep(max(0, issued+wait-monotonic()))
    finally:
        if wait:
            control.execute("ROLLBACK")
    receipt = pending.result()
    receipt["wait"] = measured if receipt["start"] <= sampled < receipt["end"] else None
    return receipt


def run(smoke):
    import psycopg
    with open("/proc/net/route", encoding="ascii") as routes:
        if any(row.split()[1] == "00000000" for row in list(routes)[1:]):
            raise RuntimeError("External route present")
    dsn = "host=db user=postgres password=isolated_lab dbname=postgres connect_timeout=4"
    with (psycopg.connect(dsn, autocommit=True) as control,
          psycopg.connect(dsn, autocommit=True) as observer, ThreadPoolExecutor(max_workers=1) as pool):
        control.execute("SET statement_timeout='3s'")
        control.execute("SET idle_in_transaction_session_timeout='3s'")
        observer.execute("SET default_transaction_read_only=on")
        for _ in range(30):
            try:
                request()
                break
            except OSError:
                sleep(1)
        else:
            raise RuntimeError("PostgREST unavailable")
        episodes = []
        for treatment in (["normal"] if smoke else schedule()):
            episodes.append([trial(control, observer, pool, treatment, i) for i in range(1 if smoke else 5)])
        return dict(episodes=episodes, external_route=False, smoke=smoke,
                    postgres=control.execute("SHOW server_version").fetchone()[0])


if __name__ == "__main__":
    if os.getenv("V87_ISOLATED") != "yes":
        raise SystemExit("Use python -m lab87.study")
    print(json.dumps(run(os.getenv("V87_SMOKE") == "yes"), allow_nan=False))
