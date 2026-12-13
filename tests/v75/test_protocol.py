from collections import Counter
import pytest

from lab75.protocol import DEV,HOLDOUT,Load,freeze,partition,tape


def test_disjoint_recipes_and_split_guard(tmp_path):
    report=freeze(tmp_path)
    assert report["counts"]==dict(train=240,calibration=120,selection=160,test=1600,shift=1600)
    dev,holdout=partition(tmp_path,DEV),partition(tmp_path,HOLDOUT)
    assert len({r["key"] for r in dev+holdout})==3720
    assert min(r["recipe"]["seed"] for r in dev+holdout)==1100000
    assert Counter(Load(**r["recipe"]).alternating for r in dev)=={False:260,True:260}
    assert tape(dev[0],DEV)==tape(dev[0],DEV)
    with pytest.raises(ValueError):
        tape(holdout[0],DEV)
    with pytest.raises(ValueError):
        tape(dict(dev[0],key="corrupt"),DEV)
