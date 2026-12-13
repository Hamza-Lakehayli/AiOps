from collections import Counter

import pytest

from lab7.replay import simulate,snapshots
from lab7.workloads import recipes,generate,regenerate,Recipe
from lab7.truth import episodes


def test_disjoint_and_label_blind():
    specs = list(recipes())
    assert Counter(r.split for r in specs)==dict(train=240,calibration=120,selection=160,test=640,shift=640)
    assert len({r.seed for r in specs})==len(specs)
    tape = generate(Recipe("train","steady",0,1,2400,True))
    run = simulate(tape)
    assert not episodes(run.attempts,run.jobs(),0,5400)["episodes"]
    assert len(list(run.receipts()))==2*len(tape.offers)
    assert all(abs(f-a-.5)<1e-6 for a,f in run.jobs())
    assert "seed" not in str(snapshots(tape,run))
    with pytest.raises(ValueError):
        regenerate(dict(vars(tape.recipe),digest="bad"))


def test_unseen_disturbance_cannot_change_prefix():
    tapes = [generate(Recipe("train",profile,0,1,2400,True)) for profile in ("steady","slow_worker")]
    runs = [simulate(t) for t in tapes]
    assert snapshots(tapes[0],runs[0])[:26]==snapshots(tapes[1],runs[1])[:26]
    assert any(e["family"]=="fulfilment_delay" for e in episodes(runs[1].attempts,runs[1].jobs(),0,5400)["episodes"])
    assert any(f-a>120 for a,f in runs[1].jobs())
