from pathlib import Path
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient
import pytest

from delivery96.console import console
from delivery96.dependencies import pins
from delivery96.recovery import inventory,transfer


def test_release_is_offline_and_requires_a_fresh_collector(tmp_path):
    app = console(tmp_path,18960)
    app.state.monitor.stop.set()
    with TestClient(app,base_url="http://127.0.0.1:18960",headers={"X-AiOps":"live"}) as c:
        assert c.get("/health/ready").status_code==503
        assert c.get("/api/live").json()["offline"]
        for provider in ("nvidia","local"):
            assert c.post("/api/incidents/unknown/ask",json={"provider":provider}).status_code==403
        assert c.post("/api/incidents/unknown/ask",json={"provider":"off"}).status_code==404
    assert not any("torch" in line or "kafka" in line for line in pins(Path("requirements.txt")))


def test_cold_restore_validates_all_databases_and_never_overwrites(tmp_path):
    primary = tmp_path/"primary"
    restored = tmp_path/"restored"
    backups = tmp_path/"backup"
    backups.mkdir()
    restored.mkdir()
    console(primary/"live",18960)
    original = inventory(primary/"live")
    assert any("learning-v85" in f for f in original)
    assert transfer(primary,backups,"backup","before")==len(original)
    transfer(restored,backups,"restore","before")
    assert inventory(restored/"live")==original
    with pytest.raises(FileExistsError):
        transfer(restored,backups,"restore","before")
    with pytest.raises(ValueError):
        transfer(primary,backups,"backup","../private")
    with closing(sqlite3.connect(backups/"before/live/workspace.sqlite")) as db:
        db.execute("CREATE TABLE changed(id INTEGER)")
    fresh = tmp_path/"fresh"
    fresh.mkdir()
    with pytest.raises(ValueError,match="mismatch"):
        transfer(fresh,backups,"restore","before")
    assert not (fresh/"live").exists()
    assert inventory(primary/"live")==original
