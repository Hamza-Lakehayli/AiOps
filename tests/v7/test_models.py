import hashlib
import pickle

import pytest
from threadpoolctl import threadpool_limits

from ops7.models import fit_candidates,load_verified,predict
from ops7.signals import compose


def test_verified_online_parity_and_holdout_exclusion(tmp_path):
    fields = [compose(i,i*2,[1,2,3],{t:(i+1,2,None,0,100,1) for t in (60,300,900)}) for i in range(50)]
    rows = [{"features":f,"label":int(i>30)} for i,f in enumerate(fields)]
    with pytest.raises(ValueError):
        fit_candidates([dict(split="test",rows=rows)],[])
    train = [dict(split="train",rows=rows)]
    fitted = fit_candidates(train,[dict(split="calibration",seed=i,rows=rows) for i in range(20)])
    path = tmp_path/"models.pkl"
    path.write_bytes(pickle.dumps(fitted))
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    restored = load_verified(path,expected)
    with threadpool_limits(limits=1):
        batch = predict(fitted,fields)
        online = predict(restored,[dict(fields[4],scenario="ignored",label=1)])[0]
        for name in ("drain","logistic","boosting","mad","isolation"):
            assert online[name] == pytest.approx(batch[4][name],abs=1e-6)
        assert len(online["probabilities"])==2
        assert predict(restored,[None])[0]["logistic"] is None
    path.write_bytes(b"bad")
    with pytest.raises(ValueError):
        load_verified(path,expected)
    one = fit_candidates([dict(split="train",rows=rows[:5])],[])
    assert "supervised" in one["disabled"] and not one["calibrators"]
