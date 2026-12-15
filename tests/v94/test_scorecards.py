import json
from shutil import copyfile

import pytest

from lab94.scorecards import calculate,load,REPORTS,SOURCES
from lab94.study import PUBLISHED


def test_frozen_comparisons_and_abstentions():
    result = calculate(load())
    cards = {(r["task"],r["group"],r["variant"]):r["metrics"] for r in result["cards"]}
    assert len(cards)==len(result["cards"])==27
    assert not result["authority"] and not result["promotion"]
    assert all(c["inference_cost_usd"] is None for c in result["cards"])
    assert cards["detection","dispatch","cold"]["f1"]==pytest.approx(1/3)
    assert cards["detection","renderer","adaptive"]["false_positive"]==51
    assert cards["prediction","shift_stress","v7"]["precision"] is None
    assert cards["prediction","shift_stress","v75"]["recall"]==pytest.approx(305/480)
    assert cards["diagnosis","synthetic","model"]["unavailable"]==2
    assert cards["diagnosis","synthetic","with_fallback"]["top1"]==9
    for group in ("progressive","progressive_impaired","shock","shock_impaired"):
        assert cards["prevention",group,"feedback"]["late"]<cards["prevention",group,"challenger"]["late"]
    assert json.loads(PUBLISHED.read_bytes())["report"]==result


def test_tampered_source_fails_before_output(tmp_path):
    for name in SOURCES:
        copyfile(REPORTS/(name+".json"),tmp_path/(name+".json"))
    path = tmp_path/"v9-reserve01.json"
    path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="Modified source"):
        load(tmp_path)


@pytest.mark.parametrize("bad",[True,-1,121,float("nan"),"20"])
def test_invalid_counts_never_become_scores(bad):
    reports = load()
    reports["v85-learning01"]["results"]["dispatch"]["adaptive"]["false_minutes"] = bad
    with pytest.raises(ValueError):
        calculate(reports)
