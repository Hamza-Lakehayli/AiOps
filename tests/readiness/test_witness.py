import hmac

import pytest

from lab_thesis.witness import Run,schedule,verdict
from shop.common import canonical


def arm(run,identity,crash=False):
    responses,receipts,outputs = [],[],{}
    for i,o in enumerate(run.offers):
        responses.append(dict(key=o.key,order_id=str(i),digest=o.digest(),sent=o.at,at=o.at+.5,status=201))
        stages = ("accepted",) if crash and i else ("accepted","completed")
        for stage in stages:
            item = dict(seq=len(receipts)+1,request_key=o.key,order_id=str(i),stage=stage,
                        at=100+o.at+(.25 if stage=="accepted" else 2))
            receipts.append(dict(receipt=item,tag=hmac.digest(b"test",canonical(item),"sha256").hex()))
            if stage=="completed":
                outputs[o.key]=o.digest()
    return dict(identity=identity,final_identity=identity,run=run.uid,operator_stop=False,restart_count=0,
                observed_until=90,utc_origin=100,responses=responses,receipts=receipts,outputs=outputs,
                exit_at=11 if crash else None,exit_code=137 if crash else None,lost_progress=crash,oom=crash,enospc=False)


def test_witness_requires_real_exit_and_earlier_effect():
    run=Run(schedule(4100,[0,10]))
    a,b=arm(run,"a"),arm(run,"b")
    keys=["test","test"]
    assert verdict(run,a,b,keys,"memory")=="inconclusive"
    a=arm(run,"a",True)
    assert verdict(run,a,arm(run,"b",True),keys,"memory")=="failed"
    assert verdict(run,a,b,keys,"memory")=="unproven"
    b["action"]=dict(run=run.uid,identity="b",family="memory",warning=4,requested=5,effective=8,
                     relief=True,restored=True)
    assert verdict(run,a,b,keys,"memory")=="prevented"
    b["action"]["effective"]=11
    assert verdict(run,a,b,keys,"memory")=="unproven"


@pytest.mark.parametrize("change",[
    lambda b:b.update(operator_stop=True),lambda b:b.update(final_identity="restarted"),
    lambda b:b["receipts"].pop(),lambda b:b["receipts"].append(b["receipts"][0]),
    lambda b:b["outputs"].clear(),lambda b:b["responses"][0].update(digest="other"),
    lambda b:b["receipts"][0].update(tag="fake"),lambda b:b["responses"][1].update(sent=8),
])
def test_invalid_pair_rejected(change):
    run=Run(schedule(4101,[0,10]))
    b=arm(run,"b")
    change(b)
    with pytest.raises(ValueError):
        verdict(run,arm(run,"a",True),b,["test"]*2,"memory")
