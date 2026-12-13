from datetime import datetime,timezone
from ops75.observations import Bin
from ops75.shadow import bins,inspect,read_bins
from ops75.features import features
from ops75.forecast import VERSION,NEVER
from ops7 import store


def test_arrival_bounded_projection_and_feature_parity(tmp_path):
    records=[]
    expected=[]
    for t in range(5,901,5):
        def event(s,k,**data):
            records.append((t-.1,t,dict(service=s,kind=k,id=str(len(records)),data=data,
                at=datetime.fromtimestamp(t-.5,timezone.utc).isoformat())))
        for service in ("gateway","fulfilment"):
            event(service,"metric",name="heartbeat",value=1)
        for name,value in (("queue_depth",5),("oldest_age",10),("arrivals",5),("completions",4)):
            event("fulfilment","metric",name=name,value=value)
        event("gateway","business",stage="checkout",result="ok",elapsed_ms=150)
        event("fulfilment","business",stage="completed",result="ok",elapsed_ms=600)
        expected.append(Bin(t,((201,150),),5,10,5,4,((t-.5,.6),)))
    records.extend([records[0],(899.9,902,dict(records[-1][2],id="future"))])
    actual=bins(records,900,900)
    assert actual==expected and features(actual)==features(expected)
    assert read_bins(tmp_path/"absent",900)==[]
    bundle=dict(version=VERSION,model=None,calibrator=None,bands={})
    policy={"policy":{"selected":NEVER,"diagnostic":NEVER}}
    assert inspect(actual,900,policy,bundle,now=lambda:916)["forecast"] is None
    result=inspect(actual,900,policy,bundle,now=lambda:901)
    assert not result["authority"] and not result["forecast"]["warning"]


def test_sqlite_only_returns_committed_scoped_events(tmp_path):
    path=tmp_path/"platform.sqlite"
    store.initialize(path)
    with store.connect(path,write=True) as db:
        for seq,(scope,available) in enumerate([("pilot/lab",900),("foreign/lab",900),
                                               ("pilot/lab",901),("pilot/lab",None)],1):
            item=dict(service="gateway",kind="metric" if seq==1 else "business",id=str(seq),
                      at="1970-01-01T00:14:59Z",data=dict(name="heartbeat",value=1) if seq==1 else
                      dict(stage="checkout",result="error",elapsed_ms=5))
            db.execute("INSERT INTO outbox VALUES(?,?,?,?,?,?,?,?)",
                       (seq,scope,"source-gateway",str(seq),"gateway",899,store.encode(item),900))
            if available:
                db.execute("INSERT INTO projection VALUES(?,?,0)",(seq,available))
    original=path.read_bytes()
    rows=read_bins(path,900)
    assert rows[-1].calls==() and path.read_bytes()==original
    assert read_bins(path,905)[-1].calls is None
