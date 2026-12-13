from random import Random
from types import SimpleNamespace

from lab7.replay import Run
from lab75.telemetry import collect,deliver
from ops75.observations import Bin,project,quality,visibility


def test_future_data_not_in_prefix_and_inclusive_freshness():
    r=Run("private",[(3,201,20),(10,201,10)],[0,1],[3,10],[10,14],15)
    rows=collect(r)
    r.finishes=[13,15]
    r.attempts[-1]=(10,504,2000)
    assert rows[:2]==collect(r)[:2]
    assert rows[1].finished==() and rows[1].calls==() and rows[1].depth==1
    assert quality(8,12,10)=="partial" and quality(12,12,11)=="unknown"
    assert quality(11,12,5)=="full" and quality(7,12,5)=="unknown"
    assert not hasattr(rows[0],"seed")


def test_blackout_delays_and_duplicates_do_not_create_observations():
    rows=[Bin(t,(),0,0,0,0) for t in range(5,2401,5)]
    data,stats=deliver(rows,SimpleNamespace(gap=lambda _:False),True)
    assert all(stats[k]>0 for k in ("dropped","delayed","duplicates"))
    assert visibility(data[420:456],"worker")[0]=="unknown"
    deliveries=[(r.end,r) for r in rows]+[(5,rows[0]),(2450,Bin(2400))]
    Random(1).shuffle(deliveries)
    assert project(deliveries,900)==rows[:180]
    assert project([(905,Bin(900,(),0,0,0,0))],900,5)==[Bin(900)]
