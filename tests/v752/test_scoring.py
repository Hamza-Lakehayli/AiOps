from dataclasses import replace

import pytest

from lab7.replay import simulate
from lab7.workloads import Recipe,generate
from lab752 import mitigation,scoring


def test_matching_cannot_reassign_a_wrong_horizon_or_double_credit():
    spans=[dict(onset=1000,confirmed=1060,recovered=1500)]
    notices=[(850,"near"),(950,"imminent"),(1000,"imminent"),(1600,"near"),(1970,"imminent")]
    counts,leads,credited=scoring.match(notices,spans,2000,"short")
    assert counts==dict(useful=1,repeated=1,ongoing=1,unmatched=1,censored=1)
    assert leads==[150] and credited=={1000}
    assert scoring.match([(940,"near")],spans,2000,"near")[0]=={"late":1}
    assert scoring.match([(819,"near")],spans,2000,"near")[0]=={"unmatched":1}
    with pytest.raises(ValueError):
        scoring.match([(950,"imminent")],spans,2000,"early")


def test_union_excludes_updates_and_setup_at_exact_boundary():
    spans=[dict(onset=1000,confirmed=1060,recovered=None)]
    times=dict(near=[850],imminent=[970],short=[850,970],early=[500])
    notices={k:[(ts[0],k if k!="short" else "near")] for k,ts in times.items()}
    result=scoring.summarize(spans,notices,times,2000)
    assert result["combined"]["any_operator_warning"]==1
    assert result["imminent"]["setup_possible"]==0
    assert result["combined"]["early_and_short"]==1


def test_preparation_does_not_act_before_a_page():
    assert mitigation.schedules(None,[(800,"near")])==({"fixed":None,"prepared":None},None)
    assert mitigation.schedules(1000,[(800,"near")])[0]==dict(fixed=1030,prepared=1000)
    assert mitigation.schedules(1000,[(990,"imminent")])[0]["prepared"]==1020
    assert mitigation.schedules(1000,[(700,"near")])[0]["prepared"]==1030
    assert mitigation._recovery([dict(confirmed=1200,recovered=None)])==600


def test_unavailable_still_costs_and_missing_work_rejected():
    tape=generate(Recipe("test","steady",0,10,2000,False))
    base=simulate(tape)
    result=mitigation.compare(tape,base,[],1300,[(1200,"near")])
    a,b=result["arms"]["passive"],result["arms"]["prepared"]
    assert b["unavailable"]==1 and b["cost_s"]==300 and a["delay_s"]==b["delay_s"]
    with pytest.raises(ValueError):
        mitigation._service(tape,replace(base,keys=[]),base,1300)
