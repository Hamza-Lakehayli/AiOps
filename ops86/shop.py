"""Optional V7.5.4 shadow decisions, available exclusively through the V7 profile route."""

import json
import os
import sqlite3
from collections import deque
from threading import Lock, Thread
import time

from .predictions import model_rows


def case_observations(db, items, scope):
    """Only authenticated, visible shop cases; never substitute a current score."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "incident_history" not in tables:
        return
    for item in items:
        row = db.execute("""SELECT snapshot FROM incident_history
                            WHERE incident=? AND transition='initial' ORDER BY revision LIMIT 1""",
                         (item["uid"],)).fetchone()
        if not row:
            continue
        initial = json.loads(row[0])
        if initial["scope"]!=scope or initial["family"]!=item["family"]:
            continue
        decision = json.loads(initial["evidence"])["decision"]
        item["detection"] = {key:decision.get(key) for key in ("onset","confirmed","value","count")}
        if item["state"]=="resolved":
            recovered = db.execute("""SELECT at FROM incident_history WHERE incident=? AND transition='recovered'
                                      ORDER BY revision LIMIT 1""",(item["uid"],)).fetchone()
            item["resolved"] = recovered[0] if recovered else None
        onset = decision.get("onset")
        if item["family"]!="fulfilment_delay" or onset is None or "decisions" not in tables:
            continue
        records = db.execute("""SELECT snapshot FROM decisions WHERE scope=? AND published BETWEEN ? AND ?
                                ORDER BY published DESC""",(scope,onset-600,onset-300))
        for raw, in records:
            forecast = json.loads(raw).get("forecast")
            if (forecast and forecast.get("value") is not None and
                    300<=onset-forecast["published"]<=600):
                item["forecast"] = forecast
                break


def compare_live(home, engine, tick, legacy):
    """Read-only scores for a single, complete shop minute, never for a host or HTTP probe."""
    from ops7.identity import SHOP
    from ops7.models import predict
    from ops7.signals import features as legacy_features
    from ops7.windows import SignalWindows
    from ops75 import features, forecast
    from ops75.shadow import SCOPE
    from threadpoolctl import threadpool_limits

    scores,policy = {},{}
    if legacy:
        report,model = legacy
        windows = SignalWindows(home/"platform.sqlite",SHOP).snapshot(SCOPE,tick)
        with threadpool_limits(limits=1):
            scores = predict(model,[legacy_features(windows)])[0]
        policy = report["policy"]
    new = forecast.score(engine.reference.bundle,[features.features(list(engine.reference.history))])[0]
    return dict(tick=tick,models=model_rows(scores,policy,new,engine.reference.policy),
                legacy_available=bool(legacy),authority=False)


class ShopInvestigations:
    """Run V8.2 once per visible case, behind the authenticated shop boundary."""
    def __init__(self, home, stop, advisor):
        self.home, self.stop, self.advisor = home, stop, advisor
        self.lock = Lock()
        self.reports = {}
        self.running = False

    def snapshot(self, cases):
        with self.lock:
            self.reports = {c["uid"]:self.reports.get(c["uid"],dict(status="pending")) for c in cases}
            if not self.running and any(r["status"]=="pending" for r in self.reports.values()):
                self.running = True
                Thread(target=self._investigate,daemon=True).start()
            return [dict(c,report=self.reports[c["uid"]]) for c in cases]

    def _investigate(self):
        from ops82.investigate import run
        from ops82.report import render
        while not self.stop.is_set():
            with self.lock:
                uid = next((k for k,r in self.reports.items() if r["status"]=="pending"),None)
                if not uid:
                    self.running = False
                    return
            try:
                report = run(self.home,uid,self.advisor)
                model = report.get("advisor",{})
                result = dict(status="ready",markdown=render(report),check=report["follow_up"]["next_check"],
                              ranking_status=model.get("status"),provider=model.get("provider"))
            except Exception:
                result = dict(status="unavailable")
            with self.lock:
                if uid in self.reports:
                    self.reports[uid] = result


class ShopForecast:
    def __init__(self, home, stop):
        self.home, self.stop = home, stop
        self.lock = Lock()
        self.thread = None
        self.value = dict(status="loading")
        self.comparisons = deque(maxlen=90)

    def attach(self, items):
        """Only actual pre-onset publications for the target family, within this authenticated profile."""
        with self.lock:
            for case in items:
                onset = case.get("detection",{}).get("onset")
                if case["family"]=="fulfilment_delay" and onset is not None:
                    case["comparison"] = next((r for r in reversed(self.comparisons)
                                               if 300<=onset-r["published"]<=600),None)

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
            from lab7 import selection, workloads
            from lab754.protocol import study
            from ops754.shadow import Monitor, read
            engine = Monitor(study("stable01"))
            try:
                legacy = selection.load(workloads.study_path(os.getenv("OPS7_STUDY","pilot02")))
            except (OSError,ValueError,KeyError):
                legacy = None
            start = int(time.time()//5)*5
            history = read(self.home/"platform.sqlite",start,1800)
            for row in history[:-1]:
                engine.step(row,None,historical=True)
            early = None
            comparison = None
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
                    if trial["early"] and not trial["stale"]:
                        early = dict(trial["early"],method=engine.reference.policy["method"])
                        try:
                            comparison = compare_live(self.home,engine,tick,legacy)
                            comparison["published"] = time.time()
                            if 0<=comparison["published"]-tick<5:
                                with self.lock:
                                    self.comparisons.append(comparison)
                            else:
                                comparison = None
                        except (OSError,sqlite3.Error,KeyError,ValueError):
                            comparison = None
                    snapshot = dict(status="stale") if trial["stale"] else dict(
                        status="ready", tick=tick, short=trial["short"], source=trial["source"],
                        comparison=comparison if comparison and 0<=tick-comparison["tick"]<60 else None,
                        early=early if early and tick-early["published"] < 60 else None, authority=False)
                    with self.lock:
                        self.value = snapshot
                tick += 1
        except Exception:
            # Missing or incompatible sealed fits must not stop local monitoring.
            with self.lock:
                self.value = dict(status="unavailable")
