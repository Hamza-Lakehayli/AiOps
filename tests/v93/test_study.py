from copy import deepcopy

from lab93.study import CHECKS,measure,verdict


def test_compare_content_including_wrong_tenant_and_missing_reads():
    readings = {1:["foreign"],2:[],3:["own"]}
    result = measure([((i,),["own"]) for i in readings],readings.get)
    assert (result["queries"],result["empty"],result["exact"])==(3,1,1)


def test_gate_requires_parity_isolation_restore_and_measured_advantage():
    row = dict(queries=60,exact=60,empty=0,p95_ms=1,checks=dict.fromkeys(CHECKS,True))
    meta = dict(sqlite=row,postgres=dict(deepcopy(row),p95_ms=.75),revisions=600)
    signal = dict(queries=20,exact=20,empty=0,visible=True)
    logs = dict(envelopes=100,archive=signal,loki=signal)
    traces = dict(spans=40,jaeger=signal,tempo=signal)
    result = verdict(meta,logs,traces)
    assert result["postgres"]=="review_only" and not result["migration"] and not result["authority"]
    assert result["trace_parity"] and result["log_parity"]
    assert all(result[k]=="hold" for k in ("tempo","jaeger","loki"))
    for changes in (dict(exact=59),dict(queries=59),dict(p95_ms=.751),dict(checks={}),
                    dict(checks=dict(row["checks"],foreign_write_blocked=False))):
        trial = dict(meta,postgres=dict(meta["postgres"],**changes))
        assert verdict(trial,logs,traces)["postgres"]=="hold"
    assert not verdict(meta,logs,dict(traces,tempo=dict(signal,exact=19)))["trace_parity"]
