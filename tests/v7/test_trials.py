from dataclasses import replace
from ops7.policy import Qualification
from lab7 import arms
from lab7.workloads import generate,Recipe


def test_all_arms_blocked_including_reactive():
    tape = generate(Recipe("main","slow_worker",0,800001,2000,True))
    blocked = Qualification("",("failed",))
    trials = [arms.run_arm(tape,arm,blocked) for arm in arms.ARMS]
    assert all(t.run==trials[0].run and not t.leases for t in trials)


def test_authorized_fixture_prefix_no_loss_and_unavailable_cost(monkeypatch):
    spec = Recipe("main","slow_worker",0,810001,2000,True)
    gate = Qualification("fixture",(),False,"drain",2)
    monkeypatch.setattr(arms,"triggers",lambda *_:iter([2600]))
    for available in (True,False):
        tape = generate(replace(spec,reserve_available=available))
        base = arms.simulate(tape)
        treatment = arms.run_arm(tape,"feedback",gate,None,dict(method="drain",threshold=2))
        assert treatment.leases[0]["start"]==2630 and treatment.leases[0]["end"]>2630
        assert treatment.run.keys==base.keys
        assert [t for t in treatment.run.finishes if t<2630]==[t for t in base.finishes if t<2630]
        assert (treatment.run.finishes!=base.finishes)==available
