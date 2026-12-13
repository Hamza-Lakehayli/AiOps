from threading import Event

from fastapi.testclient import TestClient

from logml_demo.api import create_app
from logml.v6_evidence import publish

BASE = "/api/prevention"
RUN = BASE+"/runs"


def test_missing_corrupt_and_untrusted_input(tmp_path):
    app = create_app()
    app.state.prevention_lab.root = tmp_path
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get(BASE+"/summary").status_code == 503
        publish(tmp_path/"prevention", {}, lambda _: {})
        (tmp_path/"prevention/report.json").write_bytes(b"broken")
        assert client.get(BASE+"/summary").status_code == 503
        assert client.post(RUN, json={}, headers={"origin":"http://elsewhere"}).status_code == 403
        assert client.post(RUN, json={"example":"a", "policy":"enable"}).status_code == 422
        assert client.get(RUN+"/current").json()["run"] is None
        assert client.get("/worker-report").status_code == 200


def test_late_results_cannot_replace_restarted_run(monkeypatch):
    app = create_app()
    lab = app.state.prevention_lab
    ready, release, finished = Event(), Event(), Event()
    traces = {arm:dict(frames=[dict(t=0)], events=[], truth=dict(episodes=[])) for arm in ("passive","feedback")}
    examples = {"adverse":dict(tape="a", kind="both"), "scripted_available":dict(traces=traces, kind="scripted_mechanics_only")}
    monkeypatch.setattr(lab, "_load", lambda: ({}, examples, {}))
    def delayed(*args):
        ready.set()
        release.wait(5)
        finished.set()
        raise ValueError("Late error")
    monkeypatch.setattr("logml_demo.prevention_lab.recompute", delayed)
    with TestClient(app, base_url="http://localhost") as client:
        assert client.post(RUN, json={"example":"../bad"}).status_code == 422
        start = client.post(RUN, json={"example":"adverse"}).json()
        assert ready.wait(3)
        assert client.post(RUN, json={"example":"adverse"}).status_code == 409
        assert client.post(f"{RUN}/{start['run_id']}/stop", json={}).json()["state"] == "stopped"
        new = client.post(RUN, json={"example":"scripted_available"}).json()
        release.set()
        lab.thread.join(3)
        assert finished.wait(3)
        current = client.get(RUN+"/current").json()["run"]
        assert current["run_id"] == new["run_id"] and current["state"] == "completed"
        assert current["source"] == "scripted_mechanics_only" and not current["events"]
