from lab751.live import outcome,rate
from ops751.shadow import Shadow,read
from ops75.observations import Bin
from ops75.forecast import VERSION,NEVER


def test_shadow_excludes_expired_and_historical_publications(tmp_path):
    shadow=Shadow(dict(policy=dict(selected=NEVER)),dict(version=VERSION,model=None))
    assert read(tmp_path/"missing",60)==[Bin(60)]
    for t in range(5,95,5):
        row=Bin(t,((503,100),)*5)
        data=shadow.step(row,clock=lambda:t+1,historical=True)
        assert not data["indicators"]["checkout_errors"]["page"]
    assert not shadow.step(Bin(95,((503,100),)*5),clock=lambda:102)["indicators"]["checkout_errors"]["page"]


def test_real_latency_counts_publication_not_tick():
    assert rate(900)==1 and rate(1260)==3 and rate(1440)==1
    calls=[(t,503,100) for t in range(100)]
    log=[dict(tick=80,published=82.5,forecast=None,stale=False,
              indicators={k:dict(page=k=="checkout_errors") for k in
                          ("checkout_errors","checkout_latency","fulfilment_delay")})]
    r=outcome(calls,[],log,0,100)
    assert r["families"]["checkout_errors"]["p95_s"]==2.5
    assert r["families"]["fulfilment_delay"]["p95_s"] is None
