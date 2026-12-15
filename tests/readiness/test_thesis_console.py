from fastapi.testclient import TestClient

from lab_thesis.console import workspace
from ops86.server import create_app


def test_lab_starts_empty_and_allows_only_experiment_controls(tmp_path):
    base = "http://127.0.0.1:18794"
    headers = {"X-AiOps":"live"}
    with TestClient(workspace(tmp_path/"trial"),base_url=base,headers=headers) as client:
        assert client.get("/api/trial").json()=={"trial":None,"authority":False}
        body = dict(seed=6301,family="healthy")
        for invalid in [dict(body,target="http://example.test"),dict(body,seed=-1),
                        dict(body,seed=True),dict(body,family="other")]:
            assert client.post("/api/trial/start",json=invalid).status_code==422
        assert client.post("/api/trial/start",json=dict(body,seed=5105)).status_code==409
        assert client.post("/api/trial/start",json=body,headers={"Origin":"https://elsewhere.test"}).status_code==403
        assert client.post("/api/trial/stop",json=dict(attempt="b"*32)).status_code==409
        assert client.get("/api/live").json()["incidents"]==[]
        for path in ("apps","preview","prevention/uid","lab/queue","apps/control/events"):
            assert client.post("/api/"+path,json={}).status_code==403
    with TestClient(create_app(tmp_path/"ops",collect=False),base_url="http://127.0.0.1:8790",headers=headers) as client:
        assert client.get("/api/trial").status_code==404
        assert client.post("/api/trial/start",json=body).status_code==404


def test_workspace_exposes_observed_breach_but_not_the_protected_lane(tmp_path):
    app = workspace(tmp_path)
    session = app.state.trial
    frame = dict(elapsed=10,measured=9.9,memory=91,memory_limit=100,scratch=0,scratch_limit=100,
                 accepted_orders=3,completed=2,oldest=1)
    for _ in range(2):
        session.mirror("control",frame,False)
        session.mirror("protected",dict(frame,memory=35),False)
    case, = app.state.monitor.active.values()
    assert case["reason"]=="MEMORY_PRESSURE" and case["app"]=="control" and not case["authority"]
