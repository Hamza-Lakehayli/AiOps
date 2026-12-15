from copy import deepcopy
from unittest.mock import Mock

import pytest

from ops92.archive import Archive
from ops92.envelope import prepare
from ops92.outbox import Outbox
from ops92.replay import replay
from ops86.monitor import Monitor
from ops86.monitor import http_policy


def test_historical_order_cutoff_and_no_live_effect(tmp_path):
    now = 1200
    live = Monitor(tmp_path/"live",18920,lambda:now)
    app = live.apps["aiops"]
    policy = app.policy
    box = Outbox(tmp_path/"transport.sqlite",clock=lambda:now)
    archive = Archive(tmp_path/"archive.sqlite",clock=lambda:now)
    for i,at in enumerate((1102,1100)):
        event = dict(id=str(i),at=at,namespace=policy["namespace"],service="http",version="v1",duration_ms=720)
        data = prepare(policy,event,None,None,at+1)
        box.enqueue("aiops",data)
        row = box.rows()[-1]
        assert archive.append(row) and not archive.append(row)
        now += 1
    before = deepcopy(live.snapshot())
    assert not replay(policy,archive,1200)["incidents"]
    result = replay(policy,archive)
    assert [(r["at"],r["available"]) for r in result["observations"]]==[(1100,1201),(1102,1200)]
    assert result["incidents"][0]["opened"]==1102
    assert not result["authority"] and live.snapshot()==before
    assert app.learner.journal.inspect()["revision"]==0 and not live.confirmations
    changed = deepcopy(policy)
    changed["nodes"]["http"]["version"]="v2"
    assert not replay(changed,archive)["observations"]
    with pytest.raises(ValueError):
        replay(policy,archive,now+1)
    now += 90000
    result = replay(policy,archive)
    assert result["gaps"]==2 and not result["observations"]


def test_reject_modified_and_future_observations(tmp_path):
    policy = http_policy("fixture",500)
    archive = Mock()
    data = prepare(policy,dict(id="1",at=1200,namespace=policy["namespace"],service="http",
                               version="v1",duration_ms=720),None,None,1200)
    for corrupted in (dict(data,version="v2"),dict(data,at=1201),dict(data,fields={"duration_ms":2})):
        archive.read.return_value=dict(records=[dict(seq=1,available=1200,data=corrupted)],gaps=0)
        with pytest.raises(ValueError):
            replay(policy,archive)
