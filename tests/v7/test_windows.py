from datetime import datetime, timezone
from random import Random

from ops7.windows import build, gauge, percentile, quality


def sample(t, name="heartbeat", value=1):
    return (t,t+1,dict(service="fulfilment",kind="metric",id=f"{name}-{t}",
                       at=datetime.fromtimestamp(t,timezone.utc).isoformat(),
                       data=dict(name=name,value=value)))


def test_exact_bounds_delivery_and_out_of_order_prefix():
    rows = [sample(t) for t in range(0,900,5)]+[sample(840,"queue_depth",12)]
    expected = build(rows,900,0,["fulfilment"])
    assert expected[900]["quality"]["fulfilment"]=="ready"
    assert gauge(expected,"queue_depth")==12
    for t,received,available in [(900,898,899),(899,899,901),(880,910,911),(890,880,881)]:
        rows.append((received,available,sample(t,"queue_depth",999)[2]))
    rows.extend(rows[:10])
    Random(19).shuffle(rows)
    assert build(rows,900,0,["fulfilment"]) == expected
    assert build(rows,900,0,["reports"])[60]["quality"]["reports"]=="unavailable"


def test_no_health_from_sparse_or_stale_evidence():
    assert quality([],60,900,0)=="cold_start"
    assert quality([5,10,55],60,60,0)=="partial"
    assert quality(list(range(0,50,5)),60,60,0)=="stale"
    assert quality(list(range(0,55,5)),60,60,0)=="ready"
    assert percentile([]) is None and percentile(list(range(1,21)))==19
