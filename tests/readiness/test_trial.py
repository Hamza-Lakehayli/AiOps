import pytest

from lab_readiness.trial import check,simulate,verdict
from lab_readiness.workloads import PROFILES,offers


def test_paired_results_are_reconciled_and_tampering_rejected(tmp_path):
    jobs = offers("sustained",2101)
    passive = simulate(jobs,"passive",15,False,False,tmp_path)
    candidate = simulate(jobs,"candidate",15,False,False,tmp_path)
    assert passive["late"]>0 and candidate["completed"]==passive["completed"]==len(jobs)
    assert not candidate["unauthorized"]
    with pytest.raises(ValueError):
        check(candidate,dict(candidate,late=-1))


def test_inferior_and_incomplete_results_stay_on_hold():
    c = dict(n=30,nonstarts=0,added=0,unauthorized=0,unnecessary=0,late=2)
    rows = [dict(delay=d,profile=p,impaired=m,candidate=dict(c,nonstarts=30 if p=="normal" else 0),
                 feedback=dict(c,late=1)) for p in PROFILES for m in (False,True) for d in (0,15,45)]
    assert verdict(rows,[1,3],True)=="hold"
    for row in rows:
        row["feedback"]["late"]=2
    assert verdict(rows,[1,3],True)=="candidate_for_independent_trial"
    assert verdict(rows[:-1]+[rows[0]],[1,3],True)=="hold"
    assert verdict([],None,False)=="hold"
