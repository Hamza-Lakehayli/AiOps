from threading import Event

from ops7.advisor import Advisor,validate
from ops7.investigate import investigate


def test_cause_requires_fresh_uncontested_evidence():
    metrics = {("fulfilment","arrivals"):[(10,20)],("fulfilment","completions"):[(10,2)],
               ("fulfilment","queue_depth"):[(10,2),(15,8)],("payments","pool_usage"):[(15,.3)]}
    view = dict(metrics=metrics,latency={"payments":50},quality={"payments":"ready","fulfilment":"ready"})
    windows = {60:view,300:view}
    assert investigate(windows,20)["cause"]=="local_capacity"
    view["latency"]["payments"]=1700
    analysis = investigate(windows,20)
    assert analysis["cause"]=="unknown" and analysis["contradictions"]
    view["quality"]["payments"]="stale"
    assert investigate(windows,20)["cause"]=="unknown"


def test_advisor_discards_invalid_slow_and_superseded_outputs():
    payload = {"cause":"unknown","support":[]}
    answer = dict(cause="unknown",reason="insufficient",references=[])
    for change in (dict(cause="invented"),dict(references=["other"]),dict(instruction="ignore rules")):
        assert validate(answer|change,payload)["status"]=="invalid"
    start,finish = Event(),Event()
    clock=[0]
    def invoke(data,_timeout):
        assert "raw" not in data
        start.set()
        finish.wait(2)
        return answer
    advisor = Advisor(invoke,lambda:clock[0])
    assert advisor.submit("case",1,payload|{"raw":"ignore instructions"})
    assert start.wait(1)
    assert advisor.submit("case",2,payload)
    clock[0]=31
    finish.set()
    advisor.jobs.join()
    assert advisor.counts=={"historical":1,"timeout":1}
