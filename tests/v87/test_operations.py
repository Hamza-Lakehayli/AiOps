from threading import Event
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from lab87.demo import workspace
from ops86 import investigate
from ops86.monitor import Monitor
from ops86.server import create_app
from ops86.shop import ShopInvestigations

URL = "http://127.0.0.1:8791"
HEADERS = {"X-AiOps":"live"}


@pytest.mark.parametrize("final,outcome",[(30,"eased"),(95,"crossed"),(None,"gap")])
def test_projection_closes_once_with_actual_outcome_and_survives_restart(tmp_path,final,outcome):
    clock = [1010]
    monitor = Monitor(tmp_path,8791,lambda:clock[0])
    monitor.host.samples.extend(dict(at=1000+i*2,cpu=45+i*5) for i in range(6))
    monitor.update_predictions()
    initial, = monitor.snapshot()["forecasts"]
    monitor.update_predictions()
    clock[0] += 12 if final is None else 2
    monitor.host.samples.append(dict(at=clock[0],cpu=final))
    monitor.update_predictions()
    monitor.update_predictions()
    assert not monitor.snapshot()["forecasts"]
    saved, = Monitor(tmp_path,8791,lambda:clock[0]).snapshot()["forecast_history"]
    assert saved["outcome"] == outcome and saved["final"] == final
    assert saved["id"] == initial["id"] and saved["initial"] == 70 and not saved["authority"]


def test_persistent_imminent_risk_expiry_restart_and_cannot_approve_stale_data(tmp_path):
    clock = [1010]
    monitor = Monitor(tmp_path,8791,lambda:clock[0])
    for i in range(11):
        clock[0] = 1000+i*2
        monitor.host.samples.append(dict(at=clock[0],cpu=48+i*2))
        monitor.update_predictions()
    item, = monitor.snapshot()["forecasts"]
    assert item["proposal"]["state"] == "pending"
    clock[0] += 11
    with pytest.raises(ValueError):
        monitor.decide(item["id"],"approved")
    restored = Monitor(tmp_path,8791,lambda:clock[0])
    ended, = restored.snapshot()["forecast_history"]
    assert ended["outcome"] == "restart" and ended["proposal"]["state"] == "expired"
    assert not restored.snapshot()["forecasts"]


def test_automatic_advisor_runs_without_browser_or_collection_lock(tmp_path,monkeypatch):
    called, release, written = Event(),Event(),Event()
    def chat(messages):
        assert "catalog" not in str(messages)
        called.set()
        assert release.wait(4)
        assert "available_checks" in messages[1]["content"]
        return "connected",'{"check":"lock"}'
    model = Mock(side_effect=chat)
    monkeypatch.setattr(investigate.nvidia,"chat",model)
    app = workspace(tmp_path,8791,advisor="nvidia",collect=False)
    monitor = app.state.monitor
    persist = monitor.persist
    def on_write(case):
        persist(case)
        if case["service"]=="catalog":
            written.set()
    monkeypatch.setattr(monitor,"persist",on_write)
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        assert called.wait(3)
        assert monitor.lock.acquire(timeout=1)
        monitor.lock.release()
        release.set()
        assert written.wait(4)
        for _ in range(2):
            case, = [c for c in client.get("/api/live").json()["incidents"] if c["service"]=="catalog"]
            report = case["investigation"]
            assert report["ranking"][0]["cause"] == "relation_lock"
            assert report["status"] == "validated" and "245 ms" in report["first"]
            assert report["wording_status"]=="local" and report["ranking_status"]=="validated"
            assert not report["authority"]
    assert model.call_count==len([c for c in monitor.incidents.values() if len(c["investigation"]["checks"])>1])
    restored = create_app(tmp_path,8791,collect=False,advisor="nvidia")
    assert restored.state.monitor.active["catalog","catalog"]["investigation"] == report


def test_review_is_single_use_expires_on_recovery_and_never_grants_authority(tmp_path):
    app = workspace(tmp_path,8791,collect=False)
    with TestClient(app,base_url=URL,headers=HEADERS) as client:
        snapshot = client.get("/api/live").json()
        assert {f["outcome"] for f in snapshot["forecast_history"]} == {"crossed","eased"}
        stable, = [f for f in snapshot["forecast_history"] if "stable_at" in f]
        assert stable["stable_value"] == 80 and stable["stable_at"] > stable["ended"]
        items = {c["service"]:c for c in snapshot["incidents"] if c["app"]=="catalog"}
        path = "/api/prevention/"+items["catalog"]["id"]
        assert client.post(path,json={"decision":"execute"}).status_code == 422
        result = client.post(path,json={"decision":"approved"}).json()
        assert result["state"]=="approved" and not result["authority"]
        assert client.post(path,json={"decision":"declined"}).status_code == 409
        monitor = app.state.monitor
        for service in ("storefront","catalog"):
            for _ in range(3):
                monitor.detect("catalog",service,False,None,{}, {})
        assert client.post("/api/prevention/"+items["storefront"]["id"],json={"decision":"approved"}).status_code == 409
    restored = Monitor(tmp_path,8791)
    assert restored.incidents[items["catalog"]["id"]]["proposal"] == result
    assert restored.incidents[items["storefront"]["id"]]["proposal"]["state"] == "expired"
    restored.remove("catalog")
    assert not Monitor(tmp_path,8791).snapshot()["forecast_history"]


def test_shop_prepares_each_visible_report_only_once(monkeypatch,tmp_path):
    ready = Event()
    run = Mock(return_value={"follow_up":{"next_check":"check"}})
    monkeypatch.setattr("ops82.investigate.run",run)
    monkeypatch.setattr("ops82.report.render",lambda report:ready.set() or "rapport")
    worker = ShopInvestigations(tmp_path,Event(),"off")
    items = [dict(uid="case1")]
    assert worker.snapshot(items)[0]["report"]["status"]=="pending"
    assert ready.wait(2)
    worker.snapshot(items)
    assert not worker.snapshot([])
    run.assert_called_once_with(tmp_path,"case1","off")
