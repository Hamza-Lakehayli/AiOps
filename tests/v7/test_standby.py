from types import SimpleNamespace
import httpx

from ops7.verify_action import post_check,read_summary
from shop.standby import Standby
from shop import orders,worker
from shop.common import initialize,Purchase


def test_disconnect_stops_new_claims_and_fences_restart(tmp_path):
    db = tmp_path/"orders.db"
    initialize(db,orders.SCHEMA)
    for i in range(3):
        order = Purchase(key=f"checkout-{i}",sku="mouse",quantity=1,token="accept")
        orders.submit_once(db,order,lambda _:"authorized")
    now=[0]
    stop = SimpleNamespace(is_set=lambda:False,wait=lambda _:False)
    grant = dict(permit="id",epoch=1,expires=300)
    def reply(request):
        if now[0]==1:
            raise httpx.ReadTimeout("offline")
        return httpx.Response(200,json={"grant":grant})
    with httpx.Client(base_url="http://localhost",transport=httpx.MockTransport(reply)) as api:
        unit = Standby(db,api,"key",clock=lambda:now[0],wall=lambda:now[0])
        grant["session"] = unit.session
        assert unit.step(stop)
        now[0] = 1
        assert not unit.step(stop) and unit.permit is None
        now[0] = 2
        assert not unit.step(stop)
        restarted = Standby(db,api,"key",clock=lambda:now[0],wall=lambda:now[0])
        assert not restarted.step(stop)
        grant.update(epoch=2,session=unit.session)
        assert unit.step(stop)
        now[0] = 300
        assert not unit.step(stop)
    assert worker.claim_next(db,"primary") is not None


def test_independent_verification_stops_on_missing_or_worse(tmp_path):
    base = dict(available=1,pending=10,completed=20,latency_ms=100,error_rate=0)
    assert post_check(base,None,60)=="inconclusive"
    assert post_check(base,dict(base,error_rate=.1),5)=="worse"
    assert post_check(base,base,60)=="no_improvement"
    assert post_check(base,dict(base,pending=2,completed=40),60)=="improved"
    path=tmp_path/"witness.json"
    path.write_text('{"summary":{"at":3},"tag":"invented"}')
    assert read_summary(path,"key",4) is None
