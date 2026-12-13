"""Live five-second decision writer. On restart skip the gap rather than back-page it."""

from dataclasses import asdict
import json
import os
import sqlite3
import time

from . import incidents, store
from .health import watchdog
from .identity import SHOP
from .investigate import investigate
from .rules import Condition, detect
from .windows import SignalWindows, gauge

SCOPE = "pilot/lab"


def initialize(path):
    incidents.initialize(path)
    with store.connect(path) as db:
        db.executescript("""
            CREATE INDEX IF NOT EXISTS timeline_lookup ON outbox(scope,service,received);
            CREATE TABLE IF NOT EXISTS runtime_state(
                scope TEXT PRIMARY KEY, tick INTEGER, states TEXT, snapshot TEXT
            );
            CREATE TABLE IF NOT EXISTS decisions(
                scope TEXT, tick INTEGER, published REAL, snapshot TEXT, PRIMARY KEY(scope,tick)
            );
        """)


def forecast_runner(root):
    if root is None or not (root/"validation/seal.json").exists():
        return None
    from lab7 import evidence,selection
    from lab7.evaluate import validation_inputs
    from .models import predict
    from .signals import features
    from threadpoolctl import threadpool_limits
    evidence.verify(root/"validation",validation_inputs(root))
    policy = evidence.read(root/"validation/report.json")["forecast"]
    trained,model = selection.load(root)
    candidate = trained["policy"]["selected"]
    notices = selection.Notifications(policy)

    def score(tick,windows,now):
        with threadpool_limits(limits=1):
            scores = predict(model,[features(windows)],methods=[candidate["method"]])[0]
        publication = now()
        return dict(tick=tick,published=publication,method=candidate["method"],value=scores[candidate["method"]],
                    threshold=candidate["threshold"],diagnostic=policy["method"]=="never",
                    warning=notices.emit(tick,scores,publication))
    return score


def run_tick(path, tick, score=None, advisor=None, now=time.time):
    with store.connect(path) as db:
        prior = db.execute("SELECT * FROM runtime_state WHERE scope=?",(SCOPE,)).fetchone()
        if prior and tick<=prior["tick"]:
            return None
        changes = db.execute("""SELECT o.received,o.service FROM outbox o JOIN projection p ON o.seq=p.seq
            WHERE o.scope=? AND o.received BETWEEN ? AND ? AND o.service!='reports' AND p.available<=?
            AND json_extract(o.payload,'$.kind')='change' ORDER BY o.received DESC LIMIT 4""",
                             (SCOPE,tick-900,tick,tick)).fetchall()
    states = {k:Condition(**v) for k,v in json.loads(prior["states"]).items()} if prior else {}
    windows = SignalWindows(path,SHOP).snapshot(SCOPE,tick)
    decisions = detect(states,tick,windows)
    analysis = investigate(windows,tick,changes)
    previous = json.loads(prior["snapshot"]) if prior else {}
    forecast = previous.get("forecast")
    if not forecast or forecast["tick"]//60 != tick//60:
        forecast = score(tick,windows,now) if score and tick%60==0 else None
    snapshot = dict(tick=tick,quality=windows[60]["quality"],analysis=analysis,decisions=decisions,
                    payment_p95=windows[60]["latency"].get("payments"),
                    pool_usage=gauge(windows,"pool_usage","payments"),
                    checkout_errors=decisions[0]["value"],
                    heartbeats={s:max((at for at,_ in windows[60]["metrics"].get((s,"heartbeat"),[])),
                                      default=None) for s in SHOP},
                    depth=gauge(windows,"queue_depth"),age=gauge(windows,"oldest_age"),
                    forecast=forecast,advisor="disabled" if not advisor else dict(advisor.counts))
    changed = []
    with store.connect(path,write=True) as db:
        published = now()
        for decision in decisions:
            event = incidents.reduce_incident(db,SCOPE,"checkout",dict(decision,analysis=analysis),published)
            if event:
                changed.append(event)
        raw = json.dumps(snapshot,allow_nan=False)
        db.execute("INSERT INTO decisions VALUES(?,?,?,?)",(SCOPE,tick,published,raw))
        db.execute("INSERT OR REPLACE INTO runtime_state VALUES(?,?,?,?)",
                   (SCOPE,tick,json.dumps({k:asdict(s) for k,s in states.items()}),raw))
    if advisor:
        for case in changed:
            advisor.submit(case["id"],case["revision"],analysis)
    return snapshot


def run_ticks(cfg,stop,root=None):
    from threading import Thread
    path = cfg.home/"platform.sqlite"
    initialize(path)
    Thread(target=watchdog,args=(path,SCOPE,SHOP,stop),daemon=True).start()
    advisor = None
    if os.getenv("OPS7_ADVISOR")=="on":
        from .advisor import Advisor
        advisor = Advisor()
    try:
        score = forecast_runner(root)
    except (ValueError,KeyError,OSError):
        print("Forecast unavailable: invalid evidence",flush=True)
        score = None
    while not stop.is_set():
        tick = int(time.time()//5)*5
        try:
            run_tick(path,tick,score,advisor)
        except sqlite3.OperationalError:
            print("Decision storage unavailable",flush=True)
        stop.wait(max(.1,tick+5-time.time()))
