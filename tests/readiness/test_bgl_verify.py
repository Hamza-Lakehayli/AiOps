import pytest
from lab_readiness.bgl_verify import digest_ids,reconcile
from logml_demo.continuous import manifest
from logml_demo.continuous_scoring import ContinuousScorer
from .test_bgl_source import source


@pytest.mark.parametrize("ids",["abc","aabcd","bacd"])
def test_independent_reconciliation_refuses_changed_order_or_count(tmp_path,ids):
    s = manifest(source(tmp_path))
    scorer = ContinuousScorer(s,1,[])
    scorer.cohort.digest = digest_ids(ids)
    with pytest.raises(ValueError,match="digest"):
        reconcile(tmp_path,s,scorer)
