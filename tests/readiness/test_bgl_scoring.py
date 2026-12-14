from logml.windows import iter_decisions,assign_split
from logml_demo.continuous_scoring import ContinuousScorer,chain


def test_interleaved_dense_and_inactive_nodes_match_independent_windows():
    source = dict(visible_start_epoch=0,visible_end_epoch_exclusive=4806)
    scorer = ContinuousScorer(source,2,[("cold",2000),("hot",2200)],percent=100)
    data = {"hot":[(t,"ERROR","x","") for t in range(0,2000,2)],"cold":[(30,"INFO","x","")]}
    for t in range(0,4801,60):
        scorer.accept(dict(kind="tick",ts=t))
        if t==1980:
            assert scorer.observer.index==0
        for node,events in data.items():
            for at,level,_,_ in events:
                if t<=at<t+60:
                    scorer.accept(dict(ts=at,kind="log",event=dict(location=node,level=level,event_id=str(at))))
    assert not scorer.cohort.windows
    for node,events in data.items():
        digest = ""
        for tick,values in iter_decisions(events):
            if assign_split(tick,{"test":(0,4806)}):
                digest = chain(digest,f"{tick}:{values[0]}:{sum(values[1:6])}")
        assert digest==scorer.cohort.digests[node]
    stats = scorer.summary()["quality"]["overall"]
    assert stats["hits"]==1 and stats["episodes"]==2 and stats["covered"]==2


def test_ineligible_nodes_only_count_toward_input():
    scorer = ContinuousScorer(dict(visible_start_epoch=0,visible_end_epoch_exclusive=3006),1,[],percent=0)
    scorer.accept(dict(kind="log",ts=3005,event=dict(location="other",level="ERROR",event_id="a")))
    summary = scorer.summary()
    assert summary["tail"]==summary["logs"]==1 and summary["cohort_logs"]==0
