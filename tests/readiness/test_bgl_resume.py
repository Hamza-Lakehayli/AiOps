import json
from contextlib import closing
import sqlite3

import pytest

from logml_demo.checkpoint import Checkpoint
from logml_demo.continuous import manifest,segment
from logml_demo.continuous_scoring import ContinuousScorer
from logml_demo.replay import iter_envelopes,EnvelopeValidator
from .test_bgl_source import source


def replay(root,s,cut=None,commit=True):
    db = Checkpoint(root)
    saved = db.load(s)
    scorer = ContinuousScorer(s,1,[("a",2050)],100)
    db.restore(saved,scorer)
    c = scorer.cohort
    seg = segment(root,s,200,c.last_tick,c.last_key)
    uid = "b"*32 if saved else "a"*32
    v = EnvelopeValidator(uid,None,60,s["visible_end_epoch_exclusive"],continuous=seg)
    for e in iter_envelopes(seg["expected"](),seg,uid):
        scorer.accept(v.accept(json.dumps(e)))
        if e["seq"]==cut:
            break
    if commit:
        db.save(s,"logical",scorer,12)
    return scorer.summary(),c.digests


@pytest.mark.parametrize("cut",[1,10,32])
def test_pause_in_tie_quiet_interval_or_after_decisions(tmp_path,cut):
    root = source(tmp_path,[("a",60,"a"),("b",60,"b"),("c",1700,"a"),("d",3004,"b")],3006)
    s = manifest(root)
    full = replay(root,s,commit=False)
    replay(root,s,cut=cut)
    replay(root,s,cut=1,commit=False)
    assert replay(root,s)==full
    assert Checkpoint(root).load(s)["summary"]["finished"]
    with closing(sqlite3.connect(root/"bgl.sqlite")) as db,db:
        db.execute("UPDATE events SET level='ERROR'")
    with pytest.raises(ValueError,match="mismatch"):
        Checkpoint(root).load(manifest(root))
    Checkpoint(root).reset()
    assert Checkpoint(root).load(s) is None
