import os
from time import monotonic,time

import pytest

from lab93.fixtures import cluster,wait
from lab93.metadata import TENANTS,pg_checks,postgres,revisions
from lab93.signals import logs,pair,push_logs,push_trace,query_logs,query_trace


def test_duplicate_local_ids_distinct_scopes_and_masked_payloads():
    a,b = [logs(k,100,2)[1] for k in TENANTS]
    assert a[0][1]["source_id"]!=b[0][1]["source_id"]
    assert "synthetic-private" not in str(a+b)
    assert a[0][1]["at"]<a[0][1]["received_at"]<a[0][0]
    assert pair("alpha",0,100)[0][0]==pair("beta",0,100)[0][0]


@pytest.mark.skipif(os.getenv("AIOPS_STORAGE93")!="1",reason="Disposable Docker storage fixtures required")
def test_real_storage_preflight():
    with cluster() as (client,password,compose):
        rows = list(revisions(2))
        with postgres(password,rows) as (admin,readers):
            assert all(pg_checks(admin,readers,rows).values())
        start = int(time())-10
        for tenant in TENANTS:
            push_logs(client,tenant,logs(tenant,start,2)[1])
            for engine in ("tempo","jaeger"):
                push_trace(client,engine,tenant,pair(tenant,0,start))
        deadline = monotonic()+20
        for tenant in TENANTS:
            assert wait(lambda:query_logs(client,tenant,start,start+2),deadline)
            assert query_logs(client,tenant,start,start+1)==logs(tenant,start,1)[1]
            for engine in ("tempo","jaeger"):
                spans = pair(tenant,0,start)
                def fetch():
                    return query_trace(client,engine,tenant,spans[0][0])
                assert wait(fetch,deadline)
                assert fetch()==spans
        assert compose("stats","--no-stream","--format","json")
