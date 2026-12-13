from dataclasses import replace

from ops7.identity import SHOP
from ops7.policy import Qualification,TARGET,authorize,qualification


def example(tick=100):
    return dict(tick=tick,heartbeats=dict.fromkeys(SHOP,tick-1),quality=dict.fromkeys(SHOP,"ready"),
                payment_p95=100,pool_usage=.4,checkout_errors=0,depth=12,
                analysis=dict(cause="local_capacity",support=["a"],contradictions=[]),
                forecast=dict(tick=tick,published=tick+1,method="drain",threshold=1,value=5,
                              warning=True,diagnostic=False))


def test_authority_checks_are_independent(tmp_path):
    gate = Qualification("digest",(),False,"drain",1)
    def decide(s,**changes):
        args = dict(gate=gate,target=TARGET,mode="recommend",snapshot=s,now=102,approved=True,ready=True)
        return authorize(**(args|changes))
    s = example()
    assert decide(s) is None
    for changes in (dict(gate=qualification(tmp_path)),dict(mode="observe"),dict(mode="automatic_lab"),
                    dict(disabled=True),dict(target="external"),dict(approved=False),dict(now=191),
                    dict(ready=False),dict(gate=replace(gate,reasons=("failure",)))):
        assert decide(s,**changes)
    for changes in (dict(heartbeats={}),dict(quality={}),dict(depth=0),dict(payment_p95=501),
                    dict(pool_usage=.7),dict(checkout_errors=.02),dict(forecast=None),
                    dict(analysis=dict(cause="unknown")),dict(forecast=dict(s["forecast"],diagnostic=True))):
        assert decide(s|changes)
