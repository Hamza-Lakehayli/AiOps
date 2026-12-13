import pytest

from lab753 import metrics, report


def test_urgency_update_cannot_forge_a_second_success():
    spans = [dict(onset=1300, recovered=None)]
    publications = [(1200, "near"), (1260, "imminent")]
    forged = dict(total=1, counts={"useful":2}, seconds=[100, 40])
    with pytest.raises(ValueError):
        report.check_notice(forged, publications, spans, "short")
    with pytest.raises(ValueError):
        report.check_notice(dict(total=1, counts={"useful":1}, seconds=[100]),
                            [(1200, "imminent")], spans, "imminent")


def test_equal_recall_can_hide_saved_and_lost_episodes():
    row = dict(episodes=[dict(family="a", confirmed=100, recovered=250),
                         dict(family="a", confirmed=400, recovered=550)],
               v752=dict(pages={"a":[101, 111]}), v753=dict(pages={"a":[99, 420]}))
    assert metrics.gains([row], "a") == dict(recovered_hits=1, lost_hits=1)


def test_missing_evidence_never_grants_authority():
    result = report.decision({"results":{}}, {})
    assert result["decision"] == "hold" and not result["authority"]
    assert "blackout:missing" in result["reasons"] and "shock_stress:missing" in result["reasons"]


def test_reject_unbilled_extra_capacity():
    arms = {k:dict(starts=int(k != "passive"), cost_s=300*int(k != "passive"),
                   recovery_s=400, unavailable=0, completed=100, late_jobs=3)
            for k in ("passive", "fixed", "prepared", "adaptive")}
    arms["adaptive"].update(start=1600, workers=2, duration=300)
    effect = dict(status="paired", page=1600, fixed_prep_s=30, prep_cost_s=30, offered=100, arms=arms)
    row = dict(recovery=effect, v753=dict(pages={"fulfilment_delay":[1600]}, notices={"short":[(1400, "near")]}))
    with pytest.raises(ValueError):
        report.check_service(row, [dict(confirmed=1599)], dict(reserve_available=True))
    arms["adaptive"]["cost_s"] = 600
    report.check_service(row, [dict(confirmed=1599)], dict(reserve_available=True))
