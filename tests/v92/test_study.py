from copy import deepcopy

from lab92.study import capacity,decision,reconcile


def test_capacity_preflight(tmp_path):
    assert capacity(tmp_path)


def test_wrong_scope_missing_and_duplicate_receipts_are_distinct():
    expected = {("a","one"):"ok",("b","two"):"ok"}
    rows = [dict(app="a",uid="one",state="processed",result="ok")]*2
    rows.append(dict(app="a",uid="two",state="processed",result="ok"))
    result = reconcile(expected,rows,[],[])
    assert (result["lost"],result["extra"],result["different"])==(1,2,1)


def test_gate_denies_loss_or_partial_outage():
    rejected = ["duplicate","id_conflict","version","clock"]
    rows = [dict(target=rate,submitted=rate*10,modes={name:dict(rate=rate,processed=rate*10)
                for name in ("direct","kafka")},drained=True,archived=True,incidents=3,controls=[rejected,rejected],
                slow_task_overlap=True,samples=[dict(direct=25,kafka=25)],audit=reconcile({},[],[],[]))
            for rate in (5,20)]
    outage = dict(seconds=60,acknowledged=12,pending=12,quarantined=12,replayed=12,isolated=True,
                  archived=True,drained=True,resumed=True,fresh=4,fresh_incidents=1)
    assert decision(rows,outage,True)=="review_only"
    assert decision(rows,dict(outage,quarantined=11),True)=="hold"
    assert decision(rows,dict(outage,isolated=False),True)=="hold"
    for kind in ("lost","unauthorized","duplicate_decisions","different"):
        changed = deepcopy(rows)
        changed[0]["audit"][kind]=1
        assert decision(changed,outage,True)=="hold"
