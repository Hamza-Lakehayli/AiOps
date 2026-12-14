import pytest

from lab_thesis.transfer import fresh,observe,study,compile_policy,metrics


def test_refuse_old_duplicate_or_corrupt_receipts():
    row = dict(start=100_000_000_000,end=100_001_000_000,status=200,matched=True)
    assert fresh([row],100,103)
    for rows in ([row,row],[dict(row,matched=False)],[dict(row,start=1)]):
        with pytest.raises(ValueError):
            fresh(rows,100,103)


def test_observer_refuses_controller_metadata():
    policy = compile_policy([study.DOC],study.NAMESPACE)
    with pytest.raises(ValueError,match="metadata"):
        observe(policy,[(dict(at=1,service="db",treatment="db_long"),None,None)])


def test_missing_and_misattributed_evidence_remain_in_denominator():
    finding = dict(service="catalog",mechanism="relation_lock")
    result = metrics([dict(first=None,label="lock",target="catalog",control=False),
                      dict(first=finding,label="slow",target="catalog",control=False),
                      dict(first=finding,label="brief",target="catalog",control=True)])
    assert result["misses"]==1 and result["sustained"]==2 and result["first_correct"]==1
    assert result["false_alarms"]==1 and result["false_lock_attribution"]==2
