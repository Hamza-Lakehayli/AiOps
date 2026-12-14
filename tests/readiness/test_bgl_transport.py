import json
from threading import Event

import pytest

from logml_demo.continuous import Pacer,manifest,segment,iter_range
from logml_demo.replay import EnvelopeValidator,iter_envelopes
from .test_bgl_source import source

UID = "1"*32


def test_clock_before_ties_and_true_end(tmp_path):
    root = source(tmp_path)
    scenario = segment(root,manifest(root))
    envelopes = list(iter_envelopes(iter_range(root),scenario,UID))
    v = EnvelopeValidator(UID,None,60,186,continuous=scenario)
    assert [(e["kind"],e["ts"]) for e in envelopes]==[
        ("tick",60),("log",60),("log",60),("tick",120),("log",120),("tick",180),("log",185),("end",186)]
    for e in envelopes:
        v.accept(json.dumps(e))
    assert v.ended and v.log_count==4
    for field in ("event_id","location","level"):
        v = EnvelopeValidator(UID,None,60,186,continuous=scenario)
        v.accept(json.dumps(envelopes[0]))
        altered = dict(envelopes[1],event={**envelopes[1]["event"],field:"changed"})
        with pytest.raises(ValueError,match="source mismatch"):
            v.accept(json.dumps(altered))


def test_cancellation_backpressure_and_idle_cap():
    p = Pacer(200,clock=lambda:0)
    stop = Event()
    assert not p.wait(dict(seq=2048,kind="tick"),stop,lambda _:stop.set())
    waits = []
    stop.clear()
    stop.wait = lambda n:waits.append(n)
    for seq,t in enumerate([60,60,90000]):
        assert p.wait(dict(seq=seq,kind="log",ts=t),stop,None)
    assert waits==[0,.005,2]
