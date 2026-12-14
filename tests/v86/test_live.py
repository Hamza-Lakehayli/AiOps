import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from io import BytesIO
from threading import Thread
from time import time
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from ops7.profile import Profile, digest
from ops86 import investigate
from ops86.forward import forward
from ops86.agent import forecast, endpoint
from ops86.monitor import Monitor, http_policy
from ops86.server import create_app

URL = "http://127.0.0.1:8790"
HEADERS = {"X-AiOps":"live"}
NAMESPACE = "parcel/lab/route/dispatch"


def registration():
    raw = Path("knowledge/cold-start/dispatch.md").read_bytes()
    return dict(key="dispatch",name="Livraisons",namespace=NAMESPACE,
                documents={"routes.md":base64.b64encode(raw).decode()})


def event(i, **fields):
    return dict(namespace=NAMESPACE, service="routing", version="v3", id=str(i), at=time(), **fields)


def test_real_http_outage_recovery_dedup_and_restart(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(self.server.status)
            self.end_headers()

        def log_message(self, *args):
            pass

    monitor = Monitor(tmp_path,8790)
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as target:
        target.status = 200
        target.timeout = 1
        thread = Thread(target=target.serve_forever,daemon=True)
        thread.start()
        addr = f"http://127.0.0.1:{target.server_port}/health"
        monitor.register("api","API",addr,http_policy("api",1500))
        app = monitor.apps["api"]
        try:
            monitor.sample_app(app)
            assert not monitor.incidents
            target.status = 503
            monitor.sample_app(app)
            assert not monitor.incidents
            for _ in range(3):
                monitor.sample_app(app)
            case, = monitor.incidents.values()
            assert not case["resolved"] and case["evidence"]["latest_fields"]["status"] == 503
            target.status = 200
            for _ in range(3):
                monitor.sample_app(app)
            assert case["resolved"] and not monitor.active
        finally:
            target.shutdown()
            thread.join(2)
        try:
            for _ in range(2):
                monitor.sample_app(app)
            down, = monitor.active.values()
            assert down["reason"] == "Délai de connexion dépassé"
        finally:
            app.close()
    restored = Monitor(tmp_path,8790)
    assert len(restored.incidents) == 2 and len(restored.active) == 1
    with pytest.raises(ValueError):
        restored.remove("api")


def test_origin_limits_and_document_inbox(tmp_path):
    app = create_app(tmp_path,collect=False)
    monitor = app.state.monitor
    file = tmp_path/"inbox/dispatch.jsonl"
    file.write_text(json.dumps(event(0,status=500))+"\n")
    with TestClient(app,base_url=URL) as client:
        assert client.get("/api/live").status_code == 403
        client.headers.update(HEADERS)
        assert client.get("/api/live",headers={"Host":"external.test"}).status_code == 403
        assert client.post("/api/apps",json=registration(),headers={"Origin":"https://other.test"}).status_code == 403
        assert client.get("/api/shop").status_code == 404
        assert client.post("/api/preview",json=registration()).json()["namespace"] == NAMESPACE
        assert len(monitor.apps) == 1
        assert client.post("/api/apps",json=registration()).status_code == 200
        assert client.post("/api/apps",json=registration()).status_code == 422
        service = monitor.apps["dispatch"]
        monitor.sample_app(service)
        assert not service.samples
        with file.open("a") as output:
            output.write('bad\n'+json.dumps(event(1,trace="secret-id",message="ERROR DB_ACQUIRE_TIMEOUT abc-private")))
        monitor.sample_app(service)
        assert not service.samples and service.errors == 1
        with file.open("a") as output:
            output.write("\n")
        monitor.sample_app(service)
        assert len(service.samples) == 1
        assert client.post("/api/apps/dispatch/events",json=event(2,trace="secret-id",message="ERROR DB_ACQUIRE_TIMEOUT abc-private")).status_code == 200
        snapshot = client.get("/api/live").json()
        assert len(snapshot["incidents"]) == 1 and snapshot["logs"][0]["trace"] == snapshot["logs"][1]["trace"]
        assert all(s not in json.dumps(snapshot) for s in ("secret-id","abc-private"))
        assert client.post("/api/apps/dispatch/events",json=event(3,cpu_ratio=7)).status_code == 422
        assert client.delete("/api/apps/dispatch").status_code == 409
        assert client.delete("/api/apps/aiops").status_code == 409
        assert client.post("/api/apps/aiops/events",json={}).status_code == 409
        assert client.post("/api/apps",json=dict(registration(),documents={"../bad.md":"abc"})).status_code == 422


def test_prediction_requires_two_rises_and_freshness():
    points = [dict(at=i*2,cpu=50+i) for i in range(8)]
    assert forecast(points,"cpu",90,15)["eta_s"] == 66
    assert forecast(points,"cpu",90,30) is None
    points[4]["cpu"] = 89
    assert forecast(points,"cpu",90,15) is None


def test_incident_investigation_uses_no_raw_metadata(monkeypatch,tmp_path):
    app = create_app(tmp_path,collect=False)
    cloud = Mock(return_value=("connected",'{"check":"pool"}'))
    monkeypatch.setattr(investigate.nvidia,"chat",cloud)
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        client.post("/api/apps",json=registration())
        for i in range(2):
            client.post("/api/apps/dispatch/events",json=event(i,db_wait_ms=1500,db_used=24))
        case, = client.get("/api/live").json()["incidents"]
        url = "/api/incidents/"+case["id"]
        assert client.get(url).json()["analysis"]["choices"][0] == "pool"
        assert client.post(url+"/ask",json={"provider":"nvidia"}).json()["status"] == "validated"
        assert "1500" in client.post(url+"/ask",json={"question":"Pourquoi ce diagnostic ?"}).json()["text"]
        cloud.assert_called_once()
        assert all(x not in str(cloud.call_args) for x in ("dispatch","1500","Livraisons",case["id"]))
        cloud.return_value = "connected",'{"check":"restart"}'
        assert client.post(url+"/ask",json={"provider":"nvidia"}).json()["status"] == "rejected"


def test_learning_requires_explicit_review_and_rejects_double_approval(tmp_path):
    app = create_app(tmp_path,collect=False)
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        client.post("/api/apps",json=registration())
        item = app.state.monitor.apps["dispatch"]
        start = int(time()//60)*60-120
        clock = [start]
        item.learner.clock = item.learner.journal.clock = lambda:clock[0]
        for index in range(20):
            clock[0] = start+index*3
            record = event(index,db_wait_ms=10,db_used=12,cpu_ratio=.25,duration_ms=80)
            record["at"] = clock[0]
            app.state.monitor.ingest(item,record)
        clock[0] = start+60
        app.state.monitor.sample_app(item)
        details = client.get("/api/apps/dispatch/learning").json()
        item, = details["recent"]
        url = "/api/apps/dispatch/review"
        data = dict(ref=item["ref"],decision="healthy")
        assert client.post(url,json=data).json()["revision"] == 1
        assert client.post(url,json=data).status_code == 409
        assert client.get("/api/apps/dispatch/learning").json()["counts"]["healthy"] == 1
        assert not client.get("/api/live").json()["incidents"]


def test_plain_text_forwarder_keeps_only_a_known_code_or_masked_pattern(tmp_path):
    app = create_app(tmp_path,collect=False)
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        client.post("/api/apps",json=registration())
        source = BytesIO(b"INFO user Alice@example.org completed\n" + b"w"*5000 +
                         b"\nERROR DB_ACQUIRE_TIMEOUT customer-private\nERROR DB_ACQUIRE_TIMEOUT private-id\n")
        forward(client,"dispatch","routing",source,False)
        state = client.get("/api/live").json()
        assert len(state["incidents"]) == 1 and state["logs"][0]["message"] == "DB_ACQUIRE_TIMEOUT"
        assert all(value not in json.dumps(state) for value in ("Alice","customer-private","private-id"))
        with pytest.raises(ValueError):
            forward(client,"dispatch","unknown",BytesIO(b"\n"),False)


def test_shop_registry_is_separate_and_routes_are_local_only(tmp_path):
    profile = Profile(tmp_path,tmp_path,"unused","observe")
    (tmp_path/"registry.json").write_text(json.dumps({"credentials":{"viewer":digest("view")}}))
    app = create_app(tmp_path/"console",profile=profile,collect=False)
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        assert client.get("/api/shop").status_code == 401
        assert client.get("/api/shop",headers={"Authorization":"Bearer view"}).json()["cases"] == []
        assert not (tmp_path/"platform.sqlite").exists()
        assert client.post("/api/apps", json={"key":"web","name":"web","url":"http://localhost:8000"}).status_code == 200
        assert client.delete("/api/apps/web").status_code == 200
    for url in ("http://localhost:1234@remote.test","http://example.org:80","http://127.0.0.1:8888/a?b",
                "https://127.0.0.1:80","file:///etc/hosts","http://127.0.0.1:8080/../admin"):
        with pytest.raises(ValueError):
            endpoint(url)
