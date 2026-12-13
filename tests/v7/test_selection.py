import pytest

from lab7 import evidence
from lab7.selection import DISABLED, Notifications, label, match, select


def test_bounds_cooldown_and_active_credit():
    spans = [dict(onset=2000,recovered=2200)]
    for lead, expected in [(299,0),(300,1),(600,1),(601,0)]:
        assert label(2000-lead,spans)==expected
    assert label(2000,spans) is None and label(5200,[]) is None
    counts,_ = match([1400,1700,2000,5000],spans)
    assert counts==dict(useful=1,repeated=1,ongoing=1,censored=1)
    n = Notifications(dict(method="logistic",threshold=2,persistence=2))
    assert [t for t in range(0,600,60) if n.emit(t,{"logistic":2 if t!=60 else None},t)]==[180,480]


def test_selection_cannot_open_test_or_force_alerts(tmp_path):
    row = dict(tick=900,scores=dict(logistic=1,boosting=1,drain=1))
    run = dict(split="selection",events=[],rows=[row])
    assert select([run])["selected"]==DISABLED
    with pytest.raises(ValueError):
        select([dict(run,split="test")])
    folder = tmp_path/"fit"
    evidence.publish(folder,{},lambda _:{"version":1})
    (folder/"report.json").write_text("{}")
    with pytest.raises(ValueError):
        evidence.verify(folder)
