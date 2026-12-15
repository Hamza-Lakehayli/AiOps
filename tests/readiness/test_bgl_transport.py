import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event,get_ident
from unittest.mock import Mock

import pytest

from logml_demo.continuous import Pacer,manifest,segment,iter_range
from logml_demo.replay import EnvelopeValidator,iter_envelopes,consume_run,topic_for_run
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
    now = [0.]
    p = Pacer(200,clock=lambda:now[0])
    stop = Event()
    assert not p.wait(dict(seq=2048,kind="tick"),stop,lambda _:stop.set())
    waits = []
    stop.clear()
    def wait(n):
        now[0] += n
        waits.append(n)
    stop.wait = wait
    for seq,t in enumerate([60,60,90000]):
        assert p.wait(dict(seq=seq,kind="log",ts=t),stop,None)
    assert waits==[.005,2]


def test_coarse_windows_timer_does_not_accumulate_per_event_and_burst_is_bounded():
    now = [0.]
    p = Pacer(500,clock=lambda:now[0])
    stop = Event()
    def coarse_wait(n):
        now[0] += max(.015,n)
    stop.wait = coarse_wait
    for seq in range(501):
        assert p.wait(dict(seq=seq,kind="log",ts=60),stop,None)
    assert .999<=now[0]<=1.02
    now[0]+=30
    before=now[0]
    for seq in range(501,520):
        p.wait(dict(seq=seq,kind="log",ts=60),stop,None)
    assert now[0]>before


def test_interrupted_consumer_closes_sqlite_stream_on_own_thread(tmp_path):
    root = source(tmp_path)
    scenario = segment(root,manifest(root))
    owner = []
    def read():
        owner.append(get_ident())
        try:
            yield from iter_range(root)
        finally:
            owner.append(get_ident())
    scenario["expected"] = read
    messages = []
    for event in iter_envelopes(iter_range(root),scenario,UID):
        message = Mock()
        message.error.return_value=None
        message.value.return_value=json.dumps(event)
        messages.append(message)
    consumer = Mock()
    consumer.poll.side_effect=messages
    def interrupt(e):
        if e["kind"]=="log":
            raise InterruptedError
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(consume_run,"local",topic_for_run(UID),UID,scenario,
                             consumer_factory=lambda _:consumer,on_envelope=interrupt)
        with pytest.raises(InterruptedError):
            future.result()
    assert len(owner)==2 and owner[0]==owner[1]!=get_ident()
    consumer.close.assert_called_once()
