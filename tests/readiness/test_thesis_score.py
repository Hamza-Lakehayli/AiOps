import pytest

from lab_thesis.run import matrix
from lab_thesis.score import interruption_control,score,summary
from lab_thesis.witness import Run,schedule
from .test_witness import arm


def test_matrix_is_complete_and_balanced_and_never_credits_missing_pairs():
    rows = matrix()
    assert len(rows)==len({(r["family"],r["seed"]) for r in rows})==60
    for family in {r["family"] for r in rows}:
        slots = [r["slot"] for r in rows if r["family"]==family]
        assert all(a!=b for a,b in zip(slots,slots[1:]))
    result = summary(rows)
    assert result["decision"]=="hold" and result["groups"]["memory"]["invalid"]==10


@pytest.mark.parametrize("kind",["healthy","unrelated","late","restart","dropped"])
def test_invalid_or_unverified_pair_never_receives_credit(kind):
    run = Run(schedule(5100,[0,10]))
    a,b = arm(run,"a",kind!="healthy"),arm(run,"b")
    a["frames"]=b["frames"]=[]
    b["action"]=dict(id="a",run=run.uid,identity="b",family="memory",warning=2,requested=5,effective=12,
                     relief=True,restored=True)
    if kind=="unrelated":
        a["oom"]=False
    if kind=="restart":
        b["restart_count"]=1
    if kind=="dropped":
        b["responses"].pop()
    if kind in ("restart","dropped"):
        with pytest.raises(ValueError):
            score(run,[a,b],["test"]*2,1,"memory")
    else:
        assert score(run,[a,b],["test"]*2,1,"memory")["result"]!="prevented"


def test_interruption_receipts_are_verified_without_crash_credit():
    run = Run(schedule(5200,[0,10]))
    records = [dict(arm(run,k,True),operator_stop=True,oom=False) for k in ("a","b")]
    outcome = interruption_control(run,records,["test"]*2,1)
    assert outcome["result"]=="interruption_only" and not outcome["control"]["failure"]
    with pytest.raises(ValueError):
        interruption_control(run,records,["bad"]*2,0)


def test_rehearsal_gate_is_per_family_and_requires_complete_evidence():
    rows = matrix()
    for row in rows:
        treated = row["family"] in ("memory","scratch")
        good = dict(offered=1,accepted=1,completed=1,failed=0,rejected=0,late=0,duplicates=0,failure=None)
        row["score"] = dict(control=dict(good,failure=row["family"] if treated else None),protected=good,
                            action=treated,failed_action=False,cost_s=10 if treated else 0,
                            lead=35 if treated else None,result="prevented" if treated else "control")
    assert summary(rows)["decision"]=="rehearsal_only"
    scratch = [r for r in rows if r["family"]=="scratch"]
    for r in scratch[:3]:
        r["score"]["result"]="unproven"
    assert summary(rows)["decision"]=="hold"
    scratch[0].pop("score")
    assert summary(rows)["groups"]["scratch"]["invalid"]==1
