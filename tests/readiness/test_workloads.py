import pytest
from lab9.sandbox import task
from lab_readiness.workloads import DEV, TEST, PROFILES, offers, checksum, verify, visible


def test_same_inputs_under_mask_and_independent_seeds():
    assert not set(TEST)&set(DEV)
    for profile in PROFILES:
        jobs = offers(profile,2100)
        assert checksum(jobs)==checksum(offers(profile,2100))!=checksum(offers(profile,2101))
        assert all(x.at<y.at for x,y in zip(jobs,jobs[1:]))
        assert all(j.at<120 for j in jobs[:72])
    assert offers("sustained",2100)==offers("stall",2100)
    assert not visible(180,True) and visible(180,False)


def test_receipts_not_detector_labels_and_exact_boundary():
    jobs = offers("normal",2100)[:2]
    r = [(j.key,j.at+90+j.key,task(j.key)) for j in jobs]
    assert verify(jobs,r)["late"]==1
    for invalid in (r[:-1],r+r,[(0,100,"wrong"),r[1]]):
        with pytest.raises(ValueError):
            verify(jobs,invalid)
