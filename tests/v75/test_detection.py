from ops75.observations import Bin
from ops75.detection import Detector,monitor,status
from ops75.features import features


def data(n,*,partial=False,failed=False):
    return [Bin(i*5) if partial and i%4==0 else
            Bin(i*5,((504 if failed else 201,100),)*5,1,.2,5,5,((i*5-.2,.6),))
            for i in range(1,n+1)]


def test_missing_completion_is_not_a_breach_and_unknown_does_not_resolve():
    detector=Detector()
    for row in data(200,partial=True,failed=True):
        result=detector.update(row)
    assert result[0]["state"]=="confirmed" and result[0]["visibility"]=="partial"
    assert result[2]["state"]=="healthy"
    for t in range(1005,1100,5):
        result=detector.update(Bin(t))
    assert all(r["status"]=="unknown" for r in result)
    assert detector.states["checkout_errors"].confirmed is not None


def test_pressure_and_recovery_and_short_spike():
    rows=data(180)
    for i in range(181,230):
        rows.append(Bin(i*5,(),i,150,5,0))
    result=monitor(rows)
    assert len(result["fulfilment_delay"]["pages"])==1
    assert not monitor(data(230))["fulfilment_delay"]["pages"]
    detector=Detector()
    for row in rows+data(265)[229:]:
        detector.update(row)
    assert detector.states["fulfilment_delay"].confirmed is None
    assert not monitor(data(180)+rows[180:183]+data(220)[183:])["fulfilment_delay"]["pages"]


def test_states_and_prefix():
    rows=data(180,partial=True)
    expected=features(rows)
    assert expected["arrival_rate_60"]==1 and expected["worker_coverage"]==.75
    assert features((rows+[Bin(905,(),9999,100,0,1)])[:180])==expected
    assert features(rows[:-3]+[Bin(t) for t in (890,895,900)]) is None
    assert [status("full","healthy"),status("full","healthy",anomaly=True),status("full","healthy",forecast=True),
            status("partial","confirmed"),status("partial","healthy"),status("unknown","healthy")]==[
                "healthy","anomalous","at_risk","critical","degraded_visibility","unknown"]
