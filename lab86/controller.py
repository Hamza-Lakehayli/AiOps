"""Runs only in the disposable Compose project. No access to the AiOps engine."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from time import monotonic, sleep, time
from urllib.request import Request, urlopen
from uuid import uuid4

SCHEDULE = ("db_long", *("training",)*9, "queue_short", "db_long", "cache_short", "burst_long",
            "db_short", "cache_long", "burst_short", "queue_long")
COUNT = 24
STEP = 60/COUNT
DSN = "host=db user=postgres password=postgres dbname=postgres connect_timeout=4"


def emit(**record):
    print(json.dumps(record, separators=(",", ":"), allow_nan=False), flush=True)


def http(service, uid=None, choice=None):
    request = Request("http://"+service+"/")
    if uid:
        request.add_header("Cookie", "voter_id="+uid)
        request.data = ("vote="+choice).encode()
    with urlopen(request, timeout=4) as response:
        if response.status != 200 or not response.read(65536):
            raise RuntimeError("Invalid HTTP receipt")
        return response.status


def elapsed(fn, *args):
    before = monotonic()
    result = fn(*args)
    return round(1000*(monotonic()-before), 3), result


def stamped(fn, *args):
    result = fn(*args)
    return result, time()


def wait_until(deadline):
    sleep(max(0, deadline-monotonic()))
    if monotonic()-deadline > 1.4:
        raise RuntimeError("Missed sample deadline")


def connect():
    import psycopg
    conn = psycopg.connect(DSN, autocommit=True)
    conn.execute("SET statement_timeout = '4s'")
    conn.execute("SET idle_in_transaction_session_timeout = '3s'")
    return conn


class Controller:
    def __init__(self):
        import redis
        self.queue = redis.Redis(host="redis", socket_timeout=4, socket_connect_timeout=3)
        self.cache = redis.Redis(host="cache", socket_timeout=4, socket_connect_timeout=3)
        self.db = connect()
        self.locker = connect()
        self.submitted = {}
        self.accepted = {}

    def ready(self):
        with open("/proc/net/route", encoding="ascii") as routes:
            if any(row.split()[1] == "00000000" for row in list(routes)[1:]):
                raise RuntimeError("External route present")
        for _ in range(30):
            try:
                if (self.db.execute("SELECT to_regclass('public.votes')").fetchone()[0]
                        and http("vote") and http("result") and self.queue.ping() and self.cache.ping()):
                    break
            except OSError:
                pass
            sleep(1)
        else:
            raise RuntimeError("Application not ready")
        if self.count() or self.queue.llen("votes") or self.cache.dbsize():
            raise RuntimeError("Expected empty laboratory")
        return dict(postgres=self.db.execute("SHOW server_version").fetchone()[0],
                    redis=self.queue.info("server")["redis_version"], cache=self.cache.info("server")["redis_version"],
                    external_route=False)

    def count(self):
        return self.db.execute("SELECT count(*) FROM votes").fetchone()[0]

    def submit(self):
        uid = uuid4().hex
        choice = "a" if int(uid[-1], 16) % 2 else "b"
        self.submitted[uid] = monotonic()
        duration, status = elapsed(http, "vote", uid, choice)
        self.accepted[uid] = choice
        return duration, status

    def read_cache(self):
        value = self.cache.get("snapshot")
        if value is not None:
            return True, int(value)
        value = self.count()
        self.cache.set("snapshot", value, ex=6)
        return False, value

    def queue_status(self):
        with self.queue.pipeline(transaction=True) as batch:
            depth, raw = batch.llen("votes").lindex("votes", 0).execute()
        if not depth:
            return 0, 0.
        head = json.loads(raw)["voter_id"]
        return depth, round(monotonic()-self.submitted[head], 4)

    def reconcile(self):
        rows = self.db.execute("SELECT id,vote FROM votes").fetchall()
        if len(rows) != len(self.accepted) or dict(rows) != self.accepted or self.queue.llen("votes"):
            raise RuntimeError("Unmatched or pending ballot")
        return len(rows)

    def tick(self, treatment, i, pool):
        issued = time()
        inject = treatment != "training" and i in (2, 4, 6, 8)
        long = treatment.endswith("_long")
        delay_ms = 700 if long else 45
        if inject and treatment.startswith("db_"):
            self.locker.execute("BEGIN")
            self.locker.execute("LOCK TABLE votes IN ACCESS EXCLUSIVE MODE")
            unlock = pool.submit(self.unlock, delay_ms)
        else:
            unlock = None
        if inject and treatment.startswith("queue_"):
            self.queue.client_pause(delay_ms)
        if inject and treatment.startswith("cache_"):
            self.cache.client_pause(delay_ms)
        before = monotonic()
        ops = dict(db=pool.submit(stamped, elapsed, self.count),
                   redis=pool.submit(stamped, elapsed, self.queue.ping),
                   vote=pool.submit(stamped, self.submit), result=pool.submit(stamped, elapsed, http, "result"))
        extra = []
        if i == 2 and treatment.startswith("burst_"):
            extra = [pool.submit(self.submit) for _ in range(110 if long else 5)]
        done = {k:v.result() for k,v in ops.items()}
        observed = {k:v[0] for k,v in done.items()}
        times = {k:v[1] for k,v in done.items()}
        if unlock:
            unlock.result()
        # Measure cache misses after the DB read to isolate the two probes.
        cache_ms, (hit, cached) = elapsed(self.read_cache)
        times["cache"] = time()
        for future in extra:
            future.result()
        depth, age = self.queue_status()
        times["worker"] = time()
        if not observed["redis"][1] or cached > len(self.accepted):
            raise RuntimeError("Unexpected cache or queue response")
        metrics = {k:dict(duration_ms=v[0]) for k,v in observed.items()}
        metrics["vote"]["status"] = observed["vote"][1]
        metrics["cache"] = dict(duration_ms=cache_ms)
        metrics["worker"] = dict(queue_depth=depth, oldest_age_s=age)
        return dict(at=time(), issued=issued, measured=times, elapsed_ms=round((monotonic()-before)*1000, 3),
                    metrics=metrics, cache_hit=hit, accepted=len(self.accepted), committed=observed["db"][1])

    def unlock(self, milliseconds):
        try:
            self.locker.execute("SELECT pg_sleep(%s)", (milliseconds/1000,))
        finally:
            self.locker.execute("ROLLBACK")

    def exercise(self, smoke):
        import resource
        versions = self.ready()
        emit(kind="ready", versions=versions, smoke=smoke)
        with ThreadPoolExecutor(max_workers=10) as pool:
            if smoke:
                self.tick("training", 0, pool)
                sleep(1)
                emit(kind="smoke", reconciled=self.reconcile())
                return
            start = (int(time())//60+1)*60
            if start//21600 != (start+60*len(SCHEDULE)-1)//21600:
                raise RuntimeError("Study would cross a UTC learning regime")
            anchor = monotonic()+start-time()
            for n, treatment in enumerate(SCHEDULE):
                rows = []
                for i in range(COUNT):
                    wait_until(anchor+n*60+i*STEP+.2)
                    sample = self.tick(treatment, i, pool)
                    if not start+n*60 <= sample["at"] < start+(n+1)*60:
                        raise RuntimeError("Invalid collection clock")
                    rows.append(sample)
                wait_until(anchor+(n+1)*60-.4)
                emit(kind="window", index=n, start=start+n*60, samples=rows, reconciled=self.reconcile())
            usage = resource.getrusage(resource.RUSAGE_SELF)
            emit(kind="cost", probe_cpu_s=round(usage.ru_utime+usage.ru_stime, 3), probe_peak_kib=usage.ru_maxrss)


if __name__ == "__main__":
    if os.getenv("V86_ISOLATED") != "yes":
        raise SystemExit("Use python -m lab86.study")
    Controller().exercise(os.getenv("V86_SMOKE") == "yes")
