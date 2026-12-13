from contextlib import closing
import sqlite3

import pytest

from lab753 import protocol
from ops75.observations import Bin
from ops753.forecast import Empirical, Outlook
from ops753.progress import Sampler, probe
from ops753.shadow import fuse, router


def test_operational_probe_excludes_future_and_uses_no_observer(tmp_path):
    path = tmp_path/"orders.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE orders(accepted_at REAL,completed_at REAL)")
        db.executemany("INSERT INTO orders VALUES(?,?)", [(1, 30), (16, 18), (19, None), (20, 21)])
    sample = probe(path, 20)
    assert sample == Bin(20, None, 2, 19, 2, 1, ((18, 2),))
    sampler = Sampler()
    for second in range(20, 26):
        sampler.sample(path, second)
    assert sampler.unchanged == 5 and sampler.extra == 4
    assert not probe(tmp_path/"missing", 20)
    assert fuse(Bin(25), sample)[1] == "blind"
    assert fuse(Bin(20), sample)[1] == "local_only"


def test_missing_confirmation_resets_then_rechecks_once():
    engine = router()
    events = []
    for t in range(5, 1201, 5):
        row = Bin(t, (), 160, 160, 5, 0) if t != 950 else Bin(t)
        d = engine.step(row)["fulfilment_delay"]
        if t == 950:
            assert d["state"] == "unknown"
        if d["page"]:
            events.append(t)
    assert events == [1015]
    assert not engine.step(Bin(1205))["fulfilment_delay"]["page"]


def test_no_holdout_training_and_no_unseen_cell_forecast():
    with pytest.raises(ValueError):
        protocol.tape(next(protocol.records()), True)
    with pytest.raises(ValueError):
        protocol.tape(next(protocol.records(True)))
    sample = dict(published=16, usable=True, forecast=dict(age_s=30, slope=.51, eta_s=120))
    model = Empirical({"3:5": dict(n=12, eta_s=114)})
    assert not model.step(sample, 15)["warning"]
    assert model.step(dict(sample, published=21), 20)["warning"]
    assert not Empirical({}).step(sample, 15)["warning"]


def test_countdown_keeps_long_context_then_clears_on_confirmation():
    context = Outlook()
    sample = dict(stale=False, published=20, early=dict(warning=True, published=20),
                  short=dict(event=None), indicators={"fulfilment_delay":dict(episode=None)})
    assert context.step(sample)["urgency"] == "early"
    sample.update(early=None, published=350, short=dict(event="warning", band="near", published=350))
    assert context.step(sample) == dict(urgency="near", long_context=True, authority=False)
    sample["indicators"]["fulfilment_delay"]["episode"] = 400
    assert context.step(sample) is None
