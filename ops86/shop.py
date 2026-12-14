"""Optional V7.5.4 shadow decisions, available exclusively through the V7 profile route."""

from threading import Lock, Thread
import time


class ShopForecast:
    def __init__(self, home, stop):
        self.home, self.stop = home, stop
        self.lock = Lock()
        self.thread = None
        self.value = dict(status="loading")

    def snapshot(self):
        with self.lock:
            if self.thread is None:
                self.thread = Thread(target=self._observe, daemon=True)
                self.thread.start()
            sample = self.value
        if "tick" in sample and not 0 <= time.time()-sample["tick"] <= 12:
            return dict(status="stale")
        return sample

    def _observe(self):
        try:
            from lab754.protocol import study
            from ops754.shadow import Monitor, read
            engine = Monitor(study("stable01"))
            start = int(time.time()//5)*5
            history = read(self.home/"platform.sqlite",start,1800)
            for row in history[:-1]:
                engine.step(row,None,historical=True)
            early = None
            tick = start
            while not self.stop.wait(max(0,tick-time.time())):
                if abs(time.time()-tick) >= 5:
                    # A suspension cannot be filled with retrospectively observed data.
                    with self.lock:
                        self.thread = None
                        self.value = dict(status="stale")
                    return
                observed = engine.observe(self.home,tick)
                if observed:
                    trial = observed["v754"]
                    if trial["early"]:
                        early = trial["early"]
                    snapshot = dict(status="stale") if trial["stale"] else dict(
                        status="ready", tick=tick, short=trial["short"], source=trial["source"],
                        early=early if early and tick-early["published"] < 60 else None, authority=False)
                    with self.lock:
                        self.value = snapshot
                tick += 1
        except Exception:
            # Missing or incompatible sealed fits must not stop local monitoring.
            with self.lock:
                self.value = dict(status="unavailable")
