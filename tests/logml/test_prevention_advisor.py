import json
from dataclasses import replace

from logml.prevention_agent import Observation
from logml.prevention_advisor import validate


def test_advisor_rejects_malformed_late_and_unsupported_evidence():
    obs = Observation("token", 900, 870, "ready", 3, 1, 2, 0, 31, 2)
    good = dict(action="suggest_reserve", reason="backlog_pressure", evidence=["H870"])
    assert validate(json.dumps(good), obs, True)["status"] == "valid"
    assert validate(json.dumps(good), obs, False)["overruled"] == "suggest_reserve"
    assert validate(json.dumps(good), replace(obs, tick=961), True)["status"] == "invalid"
    for bad in (dict(extra="x"), dict(action="run"), dict(evidence=["H5"]), dict(evidence=["H870"]*2)):
        assert validate(json.dumps(good | bad), obs, True)["status"] == "invalid"
