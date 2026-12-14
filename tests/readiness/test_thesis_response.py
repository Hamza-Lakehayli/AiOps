import pytest

from lab_thesis.renderer import Renderer,Mailbox
from lab_thesis.respond import message


def request(op="apply",**changes):
    args = dict(secret="private",scope="arm",uid="trial",action="id",family="memory",lease=90,now=10)
    return message(**{**args,**changes},op=op)


def test_capability_bound_to_one_worker_and_one_use(tmp_path):
    m = Mailbox(Renderer("memory",tmp_path),tmp_path/"store","private","arm")
    for change in (dict(secret="invalid"),dict(scope="other"),dict(family="scratch"),dict(now=1)):
        assert not m.consume(request(**change),10)
    assert m.consume(request(),10) and m.renderer.streaming
    assert not m.consume(request(now=11),11)
    assert not m.consume(request("heartbeat",uid="other",now=11),11)
    assert m.consume(request("restore",now=12),12)
    assert not m.renderer.streaming and not m.consume(request(now=13),13)


def test_controller_loss_rolls_back_and_rejects_stale_retry(tmp_path):
    m = Mailbox(Renderer("memory",tmp_path),tmp_path/"store","private","arm")
    assert m.consume(request(),10)
    m.read(19)
    assert m.restored==19 and not m.renderer.streaming
    assert not m.consume(request("heartbeat",now=20),20)
    with pytest.raises(ValueError):
        request("execute")


def test_acknowledgement_alone_is_not_an_effect():
    from .test_witness import arm
    from lab_thesis.witness import Run,schedule,verdict
    run = Run(schedule(4101,[0,10]))
    a,b = arm(run,"a",True),arm(run,"b")
    a["frames"] = []
    b["action"] = dict(run=run.uid,identity="b",family="memory",warning=4,requested=5,effective=8,
                       relief=True,restored=True,id="test")
    initial = dict(elapsed=4,measured=4,completed=1,memory=60,memory_limit=100,streaming=False)
    ack = dict(initial,elapsed=7,measured=7,action="test",streaming=True)
    last = dict(initial,elapsed=90,measured=90,restored=True)
    b["frames"] = [initial,ack,last]
    assert verdict(run,a,b,["test"]*2,"memory")=="unproven"
    b["frames"].insert(2,dict(ack,elapsed=14,measured=14,completed=2,memory=31))
    assert verdict(run,a,b,["test"]*2,"memory")=="prevented"
    b["action"]["cancelled"] = True
    assert verdict(run,a,b,["test"]*2,"memory")=="unproven"


def test_manual_stop_or_wrong_worker_never_issues_a_capability(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from .test_resource_watch import sample
    from lab_thesis.respond import Protection

    arms = [SimpleNamespace(identity=k) for k in ("a","b")]
    guard = Protection(tmp_path,arms,1)
    guard.notify = Mock()
    guard.stop()
    for t in range(0,50,2):
        run = SimpleNamespace(uid="trial",elapsed=lambda:t)
        for i,arm in enumerate(arms):
            frame = dict(sample(t),elapsed=t,oldest=.1,memory_limit=256*2**20,scratch_limit=64*2**20,
                         memory=(40+t)*256*2**20/100)
            guard(run,i,arm,t,frame,None)
    assert all(target.watch.confirmed for target in guard.targets)
    guard.notify.assert_not_called()
