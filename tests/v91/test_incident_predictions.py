from copy import deepcopy
import json
import sqlite3
from threading import Event

from fastapi.testclient import TestClient

from ops86.monitor import Monitor
from ops86.predictions import baseline, first_signal, model_rows
from ops86.server import create_app
from ops86.shop import case_observations, ShopForecast


def test_host_forecast_is_frozen_at_first_signal_through_recovery_and_restart(tmp_path):
    tick = [1010]
    monitor = Monitor(tmp_path,8790,lambda:tick[0])
    monitor.host.samples.extend(dict(at=1000+i*2,cpu=50+i*5,ram=48+i*5) for i in range(6))
    monitor.update_predictions()
    before = monitor.snapshot()["forecasts"]
    assert {p["field"] for p in before}=={"cpu","ram"}
    for i,cpu in enumerate((92,93,94,65,60,55)):
        tick[0] += 2
        point = dict(at=tick[0],cpu=cpu)
        monitor.host.samples.append(point)
        monitor.detect("host","cpu",cpu>=90,"CPU ≥ 90 %",dict(at=tick[0],observed=cpu,threshold=90),{},3)
        monitor.update_predictions()
        if i==3:
            row, = monitor.snapshot()["incidents"]
            assert row["healthy_streak"]==1 and row["resolved"] is None
    restored = Monitor(tmp_path,8790,lambda:tick[0])
    row, = restored.snapshot()["incidents"]
    assert (row["onset"]["at"],row["opened"],row["resolved"])==(1012,1016,1022)
    assert row["onset"]["required"]==3 and row["detection"]["rules"][0]["observed"]==94
    assert row["recovery"]["observed"]==55 and row["recovery"]["consecutive"]==3
    risk, = row["onset"]["projections"]
    assert risk["field"]=="cpu" and risk["eta_s"]==6 and risk["value"]==75
    assert row["proposal"]["state"]=="expired" and not row["authority"]
    assert not restored.snapshot()["forecasts"]


def test_only_contemporaneous_matching_predictions_can_enter_case():
    point = dict(app="host",service="machine",field="cpu",threshold=90,value=75,
                 at=1010,published=1011,eta_s=6,band="imminent")
    candidates = [dict(point,**updates) for updates in
                  [dict(published=1013),dict(app="other"),dict(field="ram"),dict(at=980),dict(threshold=89)]]
    info = first_signal(None,"cpu",1012,1014,"CPU",{"threshold":90},candidates,3)
    assert not info["projections"]


def test_baseline_is_scoped_not_future_or_excluded(tmp_path):
    app = Monitor(tmp_path,8790).apps["aiops"]
    prior = dict(window=dict(service="http",end=1020,exclusions=[],values={"duration_ms":187}),
                 comparison=dict(support=9,bands={"duration_ms":dict(upper=160,median=110)}))
    future = deepcopy(prior)
    future["window"].update(end=1080,values={"duration_ms":82})
    app.recent.extend([future,prior])
    assert baseline(app,"http",1030)["bands"][0]["value"]==187
    assert baseline(app,"other",1030) is None
    prior["window"]["exclusions"]=["gap"]
    assert baseline(app,"http",1030) is None


def test_shop_uses_only_visible_pre_onset_decisions_and_recovery(tmp_path):
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE incident_history(incident,revision,transition,at,snapshot);"
                     "CREATE TABLE decisions(scope,published,snapshot);")
    item = dict(uid="case",family="fulfilment_delay",state="resolved")
    decision = dict(onset=1000,confirmed=1060,value=.12,count=90)
    initial = dict(scope="lab",family=item["family"],evidence=json.dumps(dict(decision=decision)))
    db.execute("INSERT INTO incident_history VALUES('case',1,'initial',1061,?)",(json.dumps(initial),))
    db.execute("INSERT INTO incident_history VALUES('case',2,'recovered',1201,'{}')")
    for scope,published,value in (("lab",399,.1),("lab",610,.2),("other",655,.3),("lab",760,.4)):
        snap = json.dumps(dict(forecast=dict(published=published,method="boosting",value=value)))
        db.execute("INSERT INTO decisions VALUES(?,?,?)",(scope,published,snap))
    case_observations(db,[item],"lab")
    assert item["detection"]==decision and item["forecast"]["value"]==.2 and item["resolved"]==1201
    shadow = ShopForecast(tmp_path,Event())
    shadow.comparisons.extend([dict(published=610),dict(published=701)])
    other = dict(uid="gateway",family="checkout_latency",detection=decision)
    shadow.attach([item,other])
    assert item["comparison"]["published"]==610 and "comparison" not in other
    db.close()


def test_missing_scores_stay_missing_and_synthetic_comparison_is_separate(tmp_path):
    comparison = model_rows({"boosting":-2,"probabilities":{"boosting":0}}, {},
                            {"probability":.9,"boosting":1.3},{"method":"probability","threshold":.8})
    models = {m["model"]:m for m in comparison}
    assert models["v7_logistic"]["value"] is None
    assert models["v7_boosting"]["value"]==-2 and models["v7_boosting"]["probability"]==0
    assert models["v75_boosting"]["probability_threshold"] and models["v75_boosting"]["threshold"]==.8
    with TestClient(create_app(tmp_path,collect=False),base_url="http://127.0.0.1:8790",
                    headers={"X-AiOps":"live"}) as client:
        replay = client.get("/static/forecast-example.json").json()
        assert replay["synthetic"] and not replay["authority"]
        assert len(replay["observations"])==16
        assert all(len(o["models"])==7 for o in replay["observations"])
        live = client.get("/api/live").json()
        assert not live["incidents"] and "v7_logistic" not in json.dumps(live)
        assert client.get("/api/shop").status_code==404
