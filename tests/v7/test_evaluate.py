from lab7.evaluate import verdict
from lab7.metrics import aggregate, indices, page_metrics
from lab7.selection import DISABLED, match


def test_hand_count_and_insufficient_support():
    spans = [dict(onset=1000,confirmed=1060,recovered=1500)]
    for lead in (299,300,600,601):
        assert match([1000-lead],spans)[0]["useful"]==int(300<=lead<=600)
    record = page_metrics(spans,[995,1061,1100],3600)
    stats = aggregate([record],indices(["steady"]),.9)
    assert stats["recall"]==1 and stats["precision"]==1/3 and stats["burden"]==48
    assert "support" in stats["failures"] and stats["p50_p95_seconds"]==[1,1]


def test_no_promotion_on_incomplete_or_expensive_shift():
    policy = dict(selected={"method":"logistic"},eligible={"logistic":{}})
    results = {k:dict(comparisons=dict(logistic=dict(runs=640,failures=[],burden=.4)))
               for k in ("test","shift","test_stress","shift_stress")}
    results["shift_stress"]["comparisons"]["logistic"]["burden"] = 1
    assert verdict(policy,results)[0]==DISABLED
