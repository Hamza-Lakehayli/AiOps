import pytest

from lab751 import evaluate,metrics
from lab7.metrics import indices
from ops75.observations import Bin


def test_incident_categories_and_credit():
    spans=[dict(onset=100,confirmed=130,recovered=400)]
    result=metrics.match_pages(spans,[40,110,130,300,415],200,{})
    assert result["counts"]=={"unmatched":1,"premature":1,"useful":1,"repeated":1,"post_recovery":1}
    assert metrics.stats([result],indices(["test"]),.9)["precision"]==.2
    assert metrics.decision({})["offline"]=="hold"
    with pytest.raises(ValueError):
        metrics.paired([result],[dict(result,total=2)],indices(["test"]))


def test_cost_is_by_service_not_per_family_and_duplicate_batches_fail():
    rows=[Bin(i*5,((201,1400),(500,5),(201,150),(201,100),(201,105)),0,0,0,0) for i in range(1,205)]
    result,coverage=evaluate.detect(rows,{"episodes":[]})
    assert coverage["v751"]["gateway"]==120
    assert result["checkout_errors"]["v751"]["exposure"]==120
    with pytest.raises(ValueError):
        evaluate.check_batch([dict(key="a")],[dict(key="a",stress=True)]*2)
