"""storage01: point-in-time retrieval on disposable, scoped stores."""

import argparse
import json
from math import ceil
from pathlib import Path
import platform
import re
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic,perf_counter_ns,time

from lab7 import evidence
from ops7.profile import ROOT
from ops92.archive import Archive
from ops92.outbox import encode
from .fixtures import cluster,COMPOSE,TEMPO,wait
from .metadata import TENANTS,revisions,local,local_checks,lookup,postgres,pg_read,pg_checks
from .signals import DOC,logs,pair,push_logs,push_trace,query_logs,query_trace


PROTOCOL = ROOT/"docs/plans/v93-storage.md"
STUDY = ROOT/"artifacts/demo/v93/storage01"
PUBLISHED = ROOT/"docs/evidence/v93-storage01.json"
SERVICES = ("postgres","loki","tempo","jaeger-a","jaeger-b")
CHECKS = {"foreign_read_blocked","foreign_write_blocked","restored","rollback","deleted","expired"}


def inputs():
    return dict(schema=1,protocol=evidence.digest(PROTOCOL),compose=evidence.digest(COMPOSE),
                tempo=evidence.digest(TEMPO),document=evidence.digest(DOC),
                code=evidence.code("lab93.study","lab93.metadata","lab93.fixtures","lab93.signals",
                                   "ops93.history","ops86.server","ops86.monitor","ops92.archive",
                                   "ops92.outbox","ops92.envelope","ops84.policy","ops84.stream","ops85.patterns"))


def measure(cases,fetch):
    durations = []
    exact = empty = 0
    for params,expected in cases:
        start = perf_counter_ns()
        actual = fetch(*params)
        durations.append((perf_counter_ns()-start)/1e6)
        exact += actual==expected
        empty += not actual
    durations.sort()
    def percentile(q):
        return round(durations[ceil(q*len(durations))-1],5)
    return dict(queries=len(cases),exact=exact,empty=empty,p50_ms=percentile(.5),p95_ms=percentile(.95))


def memory(raw):
    # Compose versions emit either an array or newline-delimited objects.
    rows = json.loads(raw) if raw.startswith("[") else [json.loads(line) for line in raw.splitlines()]
    result = {}
    for row in rows:
        name = row.get("Service") or next(s for s in SERVICES if row["Name"].endswith("-"+s+"-1"))
        usage = row["MemUsage"].split("/")[0].strip()
        if name not in SERVICES or not re.fullmatch(r"\d+(\.\d+)?[KMG]?i?B",usage):
            raise ValueError("Invalid resource sample")
        result[name] = usage
    if set(result)!=set(SERVICES):
        raise ValueError("Missing container")
    return result


def metadata(path,password):
    rows = list(revisions())
    queries = []
    for i in range(60):
        tenant = i%2
        case = (i//2*17)%100
        step = i%3
        key,ref,uid,at,facts = rows[tenant*300+case*3+step]
        queries.append(((key,ref,uid,at),[dict(facts,available=at)]))
    with local(path,rows) as (source,restored),postgres(password,rows) as (admin,readers):
        sqlite = measure(queries,lambda *args:lookup(source,*args))
        pg = measure(queries,lambda key,*args:pg_read(readers[key],key,*args))
        sqlite.update(bytes=path.stat().st_size,checks=local_checks(source,restored,rows))
        pg.update(checks=pg_checks(admin,readers,rows))
        return dict(revisions=len(rows),sqlite=sqlite,postgres=pg)


def journals(path,client):
    start = int(time())-120
    now = start
    archive = Archive(path,clock=lambda:now)
    policies,batches = {},{}
    for tenant in TENANTS:
        policies[tenant],batches[tenant] = logs(tenant,start)
        push_logs(client,tenant,batches[tenant])
    for i in range(50):
        for j,tenant in enumerate(TENANTS):
            now,data = batches[tenant][i]
            archive.append(dict(seq=i*2+j+1,uid=data["source_id"],digest=data["digest"],payload=encode(data)))
    deadline = monotonic()+20
    visible = wait(lambda:all(len(query_logs(client,k,start,now))>=50 for k in TENANTS),deadline)
    queries = []
    for i in range(20):
        tenant = TENANTS[i%2]
        count = 25 if i%4<2 else 50
        queries.append(((tenant,start+count),batches[tenant][:count]))
    def local_read(key,until):
        return [(r["available"],r["data"]) for r in archive.read(policies[key],until)["records"]]
    baseline = measure(queries,local_read)
    baseline["bytes"] = path.stat().st_size
    loki = measure(queries,lambda key,until:query_logs(client,key,start,until))
    loki["visible"] = visible
    return dict(envelopes=100,archive=baseline,loki=loki)


def traces(client):
    start = int(time())-60
    queries = []
    for i in range(10):
        for tenant in TENANTS:
            spans = pair(tenant,i,start)
            queries.append(((tenant,spans[0][0]),spans))
            for engine in ("tempo","jaeger"):
                push_trace(client,engine,tenant,spans)
    result = dict(spans=40)
    for engine in ("tempo","jaeger"):
        def fetch(tenant,trace):
            return query_trace(client,engine,tenant,trace)
        visible = wait(lambda:all(len(fetch(*args))>=2 for args,_ in queries),monotonic()+20)
        result[engine] = dict(measure(queries,fetch),visible=visible)
    return result


def verdict(meta,logs,traces):
    def complete(row,n):
        return row["queries"]==row["exact"]==n and not row["empty"]
    def safe(row):
        return set(row["checks"])==CHECKS and all(v is True for v in row["checks"].values())
    reference,pg = meta["sqlite"],meta["postgres"]
    qualified = (meta["revisions"]==600 and all(complete(r,60) and safe(r) for r in (reference,pg))
                 and 0<pg["p95_ms"]<=.75*reference["p95_ms"])
    # The secondary indexes have no verified tenant deletion + restore drill.
    # Exact reads alone cannot make them a replacement for retained evidence.
    return dict(postgres="review_only" if qualified else "hold",loki="hold",tempo="hold",jaeger="hold",
                log_parity=logs["envelopes"]==100 and logs["loki"]["visible"] and
                           all(complete(logs[k],20) for k in ("archive","loki")),
                trace_parity=traces["spans"]==40 and
                             all(traces[k]["visible"] and complete(traces[k],20) for k in ("tempo","jaeger")),
                migration=False,authority=False)


def build(_stage):
    import psycopg
    with TemporaryDirectory() as directory,cluster() as (client,password,compose):
        root = Path(directory)
        meta = metadata(root/"metadata.sqlite",password)
        logs = journals(root/"logs.sqlite",client)
        spans = traces(client)
        usage = memory(compose("stats","--no-stream","--format","json"))
    return dict(metadata=meta,logs=logs,traces=spans,memory=usage,decision=verdict(meta,logs,spans),
                versions=dict(python=platform.python_version(),sqlite=sqlite3.sqlite_version,psycopg=psycopg.__version__))


def verify():
    digest = evidence.verify(STUDY,inputs())
    report = evidence.read(STUDY/"report.json")
    if (report["decision"]!=verdict(report["metadata"],report["logs"],report["traces"])
            or evidence.read(PUBLISHED)!=dict(seal=digest,report=report)):
        raise ValueError("Published results do not match the sealed study")
    return digest,report["decision"]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["run","verify"])
    parser.add_argument("--study",choices=["storage01"],required=True)
    args = parser.parse_args()
    if args.command=="run":
        print(json.dumps(evidence.publish(STUDY,inputs(),build),indent=2))
    else:
        print(*verify())
