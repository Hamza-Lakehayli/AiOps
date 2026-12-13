import pytest

from lab752 import report,scoring
from ops7.rules import FAMILIES


def test_forged_short_or_long_credit_refused():
    row=dict(opportunities=1,total=1,counts={"useful":1},seconds=[90],setup_possible=1,exposure=900)
    stats=dict(opportunities=1,episodes=1,counts={"useful":1},useful=1,emissions=1,days=900/86400,
               precision=1,recall=1,burden=0,missed=0,setup_possible=1)
    report.verify_forecast([row],stats,"near")
    for wrong in ("early","imminent"):
        with pytest.raises(ValueError):
            report.verify_forecast([row],stats,wrong)


def test_fast_live_sample_never_enables_execution():
    episode=dict(total=1,exposure=2160,emitted=1,p95_s=.4,counts={"useful":1})
    timed=dict(integrity=True,matched=4,offered=2,starts=0,missing=0,unexpected=0,stale=0,
               families={k:dict(v752=episode) for k in FAMILIES},
               forecasts=dict.fromkeys(scoring.HORIZONS,episode))
    verdict=report.release(dict(decision={"reasons":[]}),timed)
    assert verdict["decision"]=="hold" and len(verdict["reasons"])==3
    assert not verdict["authority"]
