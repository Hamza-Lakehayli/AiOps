import json

import pytest

from ops7 import incidents, store
from ops7.identity import Principal


def test_atomic_paging_acknowledgements_and_recovery(tmp_path):
    path = tmp_path/"cases.db"
    incidents.initialize(path)
    scope = "pilot/lab"
    operator = Principal("operator","operator",frozenset(["gateway"]))
    def decision(t, state="confirmed"):
        row = dict(family="checkout_errors",tick=t,onset=0,state=state,trace="t")
        symptoms = [dict(id="match",scope=scope,service="payments"),dict(id="foreign",scope="other",service="orders"),
                    dict(id="unrelated",scope=scope,service="reports")]
        with store.connect(path,write=True) as db:
            return incidents.reduce_incident(db,scope,"checkout",row,t,symptoms=symptoms)
    first = decision(30)
    assert json.loads(first["evidence"])["links"] == ["match"]
    for _ in range(100):
        assert decision(30) is None
    assert decision(925) is None
    assert decision(930)["revision"] == 2
    with pytest.raises(store.Refusal) as conflict:
        incidents.transition(path,operator,first["id"],1,"old","acknowledged",935)
    assert conflict.value.status==409
    ack = incidents.transition(path,operator,first["id"],2,"a","acknowledged",940)
    incidents.initialize(path)
    assert incidents.transition(path,operator,first["id"],2,"a","acknowledged",950)==ack
    assert decision(1900) is None
    assert decision(1910,"unknown") is None
    assert decision(2050,"recovered")["state"] == "resolved"
    with store.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM inbox").fetchone()[0]==2
        assert db.execute("SELECT COUNT(*) FROM incident_history").fetchone()[0]==4


def test_rollback_does_not_leave_ghost_page(tmp_path):
    path = tmp_path/"cases.db"
    incidents.initialize(path)
    with pytest.raises(InterruptedError), store.connect(path,write=True) as db:
        incidents.reduce_incident(db,"pilot/lab","checkout",
                                  dict(family="checkout_latency",tick=60,onset=30,state="confirmed"),60)
        raise InterruptedError
    with store.connect(path) as db:
        for table in ("processed_ticks","incidents","inbox","incident_history"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]==0
