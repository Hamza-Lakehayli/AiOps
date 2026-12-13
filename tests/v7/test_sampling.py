"""A write assigned an earlier timestamp need not be visible to a simultaneous sampler."""

from threading import Event,Thread
import time

from shop import orders
from shop.common import initialize,Purchase,transaction
from shop.telemetry import Exporter


def test_business_signals_follow_commit_order_not_writer_clock(tmp_path):
    path=tmp_path/"orders.sqlite"
    initialize(path,orders.SCHEMA)
    exporter=Exporter("fulfilment","test",tmp_path,jobs=path)
    started,release=Event(),Event()
    def writer():
        with transaction(path) as db:
            db.execute("INSERT INTO orders(id,request_key,digest,payload,status,accepted_at) "
                       "VALUES(?,?,?,?,?,?)",("1"*32,"first-key","sample","{}","accepted",time.time()))
            started.set()
            release.wait(5)
    thread=Thread(target=writer)
    thread.start()
    try:
        assert started.wait(2)
        exporter.sample()
    finally:
        release.set()
        thread.join(5)
    orders.submit_once(path,Purchase(key="next-order",sku="mouse",quantity=1,token="accept"),
                       lambda _:"authorized")
    exporter.sample()
    exporter.sample()
    events=list(exporter.queue.queue)
    exporter.close()
    observed=[e["data"]["transaction_ref"] for e in events if e["kind"]=="business"]
    assert len(observed)==len(set(observed))==2 and "1"*32 in observed
