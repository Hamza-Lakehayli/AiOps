from ops7 import runtime,store


def test_runtime_does_not_republish_or_turn_absence_into_health(tmp_path):
    path = tmp_path/"runtime.db"
    runtime.initialize(path)
    first = runtime.run_tick(path,1200,now=lambda:1201)
    assert all(d["state"]=="unknown" for d in first["decisions"])
    runtime.initialize(path)
    assert runtime.run_tick(path,1200,now=lambda:1202) is None
    runtime.run_tick(path,1220,now=lambda:1221)
    with store.connect(path) as db:
        assert db.execute("SELECT count(*) FROM decisions").fetchone()[0]==2
        assert db.execute("SELECT count(*) FROM inbox").fetchone()[0]==0
