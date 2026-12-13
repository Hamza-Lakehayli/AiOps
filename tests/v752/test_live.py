from lab752.live import analyze
from ops75.observations import Bin
from ops75.forecast import NEVER,VERSION
from ops752.shadow import Shadow


def test_no_publication_from_history_or_stale_rows():
    monitor=Shadow({"policy":{"selected":NEVER}},dict(version=VERSION,model=None,bands={}))
    for t in range(5,95,5):
        item=monitor.step(Bin(t,((503,10),)*5),clock=lambda:t+1,historical=True)
        assert not any(d["page"] or d["baseline_page"] for d in item["indicators"].values())
    data=monitor.step(Bin(120),clock=lambda:126)
    assert not data["short"]["usable"] and not data["early"]["warning"]
    assert not data["authority"] and data["stale"]


def test_decisions_timed_at_publication_and_no_missing_incident_claim():
    monitor=Shadow({"policy":{"selected":NEVER}},dict(version=VERSION,model=None,bands={}))
    timeline=[monitor.step(Bin(t,((503,10),)*5),clock=lambda:t+.75) for t in range(5,115,5)]
    report=analyze([(t,503,10) for t in range(110)],[],timeline,0)
    assert report["families"]["checkout_errors"]["v752"]["seconds"]==[10.75]
    assert report["families"]["fulfilment_delay"]["v752"]["p95_s"] is None
