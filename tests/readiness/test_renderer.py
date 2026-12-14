import pytest

from lab_thesis.renderer import PAGES,Renderer
from lab_thesis.workload import expected,measure
from lab_thesis.witness import schedule
from shop.common import initialize,Purchase,transaction
from shop.orders import SCHEMA,submit_once


@pytest.mark.parametrize("mode",["memory","scratch"])
def test_equivalence_and_owned_scratch_only(tmp_path,mode):
    other = tmp_path/"unrelated"
    other.write_text("retain")
    r = Renderer(mode,tmp_path)
    job, = schedule(4100,[0])
    before = r.report(job.body())
    assert expected(job,PAGES[mode])==before["preview"]
    r.stream()
    assert not r.pages and not r.closed and r.report(job.body())==before
    assert list(tmp_path.iterdir())==[other]


def test_claim_fenced_and_completed_once(tmp_path):
    store = tmp_path/"orders.sqlite"
    initialize(store,SCHEMA+"CREATE TABLE reports(id TEXT PRIMARY KEY,digest TEXT,preview TEXT,pages INTEGER);")
    job, = schedule(4100,[0])
    submit_once(store,Purchase(**job.body()),lambda _:"authorized")
    r = Renderer("memory",tmp_path)
    assert r.work(store) and not r.work(store)
    with transaction(store,write=False) as db:
        assert db.execute("SELECT count(*) FROM receipts").fetchone()[0]==2
        assert db.execute("SELECT digest FROM reports").fetchone()[0]==job.digest()


def test_no_trial_outside_limits_or_unbounded_schedule(tmp_path,monkeypatch):
    from lab_thesis import renderer
    monkeypatch.setattr(renderer,"sample",lambda _:dict(memory_limit=0,scratch_limit=0))
    with pytest.raises(RuntimeError,match="limits"):
        renderer.run(tmp_path/"orders.sqlite","memory")
    with pytest.raises(ValueError,match="Unbounded"):
        measure([],4102,[0,300],301)
    assert not list(tmp_path.iterdir())


def test_worker_does_not_complete_on_report_failure(tmp_path,monkeypatch):
    store = tmp_path/"orders.sqlite"
    initialize(store,SCHEMA)
    job, = schedule(4100,[0])
    submit_once(store,Purchase(**job.body()),lambda _:"authorized")
    r = Renderer("scratch",tmp_path)
    def fail(payload):
        raise OSError("report unavailable")
    monkeypatch.setattr(r,"report",fail)
    with pytest.raises(OSError):
        r.work(store)
    with transaction(store,write=False) as db:
        assert db.execute("SELECT finished FROM jobs").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM receipts WHERE stage='completed'").fetchone()[0]==0
