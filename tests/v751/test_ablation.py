from types import SimpleNamespace

import numpy as np
import pytest

from lab751.ablation import GROUPS,masked,matched_margin,variant_runs
from ops75.forecast import NAMES,matrix


def test_mask_removes_missingness_and_does_not_mutate_baseline():
    raw=dict.fromkeys(NAMES,1.)
    raw["service_trend"]=None
    for variant,fields in GROUPS.items():
        x=matrix([masked(raw,variant),masked(dict.fromkeys(NAMES,9.),variant)])
        for name in fields:
            idx=NAMES.index(name)
            assert not x[:,(idx,idx+len(NAMES))].any()
    assert raw["service_trend"] is None
    assert masked(None,"trends") is None


def test_training_exclusions_never_consume_holdout_and_keep_calibration():
    runs=[dict(seed=i,split="train",stress=bool(i%2),alternating=i>=2) for i in range(4)]
    assert len(variant_runs(runs,"clean_only","train"))==2
    assert len(variant_runs(runs,"regular_only","train"))==2
    assert len(variant_runs([dict(r,split="calibration") for r in runs],"regular_only","calibration"))==4
    with pytest.raises(ValueError):
        variant_runs([dict(split="test")],"clean_only","test")


def test_equivalent_margin_is_not_refitted():
    calibration=SimpleNamespace(coef_=np.array([[2.]]),intercept_=np.array([-1.]))
    margin=matched_margin(dict(calibrator=calibration),dict(method="probability",threshold=.8,persistence=2))
    assert 1/(1+np.exp(1-2*margin["threshold"]))==pytest.approx(.8)
