from threading import Event

from logml_demo.qwen_worker import QwenWorker


def test_slow_worker_drains_every_log_window_in_order_after_replay():
    started, release = Event(), Event()
    attempted = []

    def inference(window):
        attempted.append(window)
        started.set()
        assert release.wait(3)
        return dict(status="valid", decision="no_warning", evidence=[], seconds=1)

    worker = QwenWorker("run-id", "node", load=lambda: inference)
    worker.push(dict(event_id="bgl:1", ts=1790, location="node", level="FATAL",
                     component="APP", message="error"))
    worker.tick(1800)
    assert started.wait(2)
    worker.push(dict(event_id="bgl:2", ts=1800, location="node", level="INFO",
                     component="APP", message="after tick"))
    worker.push(dict(event_id="bgl:3", ts=1850, location="node", level="FATAL",
                     component="APP", message="same window"))
    worker.tick(1860)
    worker.tick(1920)  # No new log, so no redundant job.
    worker.push(dict(event_id="bgl:4", ts=2390, location="node", level="INFO",
                     component="APP", message="last log"))
    worker.tick(2400)
    worker.close(cancel=False, cursor=3000)
    assert worker.snapshot()["pending"] == 2 and worker.busy()
    release.set()
    worker._thread.join(3)
    snapshot = worker.snapshot()
    assert snapshot["counters"] == dict(scheduled=3, completed=3, expired=3, failed=0, cancelled=0,
                                        lines_queued=4, lines_analyzed=4, lines_validated=4)
    assert [window.tick for window in attempted] == [1800, 1860, 2400]
    assert [item["lines"] for item in snapshot["history"]] == [1, 2, 1]
    assert [event.event_id for event in attempted[0].evidence] == ["bgl:1"]
    assert not snapshot["busy"] and snapshot["current"] is None
    assert snapshot["latest"]["run_id"] == "run-id"
    assert snapshot["latest"]["publication_cursor"] == 3000


def test_stopped_worker_cannot_publish_old_result():
    started, release = Event(), Event()

    def inference(window):
        started.set()
        assert release.wait(3)
        return dict(status="valid", decision="warn", evidence=[], seconds=1)

    worker = QwenWorker("previous", "node", load=lambda: inference)
    worker.push(dict(event_id="bgl:1", ts=1790, location="node", level="INFO", component="APP", message="log"))
    worker.tick(1800)
    assert started.wait(2)
    worker.push(dict(event_id="bgl:2", ts=1850, location="node", level="INFO", component="APP", message="next"))
    worker.tick(1860)
    worker.close(cancel=False, cursor=2400)
    assert worker.busy()
    worker.close(cancel=True)
    assert not worker.snapshot()["busy"]
    release.set()
    worker._thread.join(3)
    assert worker.snapshot()["history"] == []
    assert worker.snapshot()["counters"]["cancelled"] == 2
