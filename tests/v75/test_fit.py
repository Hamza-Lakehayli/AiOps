import hashlib
import pickle

import pytest

from lab75.fit import select
from ops75.features import NAMES
from ops75 import forecast


def test_calibration_and_batch_single_identity(tmp_path):
    rows=[dict(features={k:i for k in NAMES},label=int(i>=40)) for i in range(60)]
    group=[dict(seed=1,split="train",rows=rows)]
    cal=[dict(seed=i,split="calibration",rows=rows) for i in range(20)]
    model=forecast.train(group,cal)
    assert model["calibrator"] is not None
    path=tmp_path/"challenger.pkl"
    path.write_bytes(pickle.dumps(model))
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    restored=forecast.load(path,sha)
    batch=forecast.score(model,[r["features"] for r in rows])
    assert forecast.score(restored,[rows[7]["features"]])[0]==pytest.approx(batch[7],abs=1e-6)
    path.write_bytes(b"broken")
    with pytest.raises(ValueError):
        forecast.load(path,sha)
    for split in ("test","shift"):
        with pytest.raises(ValueError):
            forecast.train([dict(group[0],split=split)],cal)
        with pytest.raises(ValueError):
            select([dict(group[0],split=split)])


def test_noop_on_unreliable_selection():
    runs=[dict(seed=1,split="selection",events=[],stress=s,
               rows=[dict(tick=900,scores=dict.fromkeys(forecast.METHODS,1),features={})]) for s in (True,False)]
    assert select(runs)["selected"]==forecast.NEVER
    assert forecast.drift({"depth":100},{"depth":[0,50]})==["depth"]
