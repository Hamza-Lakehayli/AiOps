"""Offline-only publication. One local writer and an hourly UTC watermark."""

from contextlib import closing
import os
import sqlite3
import time

from logml.tracking import publish
from .study import HOME,verify


def validate(cards):
    import pandas as pd
    import pandera.pandas as pa

    schema = pa.DataFrameSchema({
        "source":pa.Column(str),
        "source_sha256":pa.Column(str,pa.Check.str_matches(r"^[0-9a-f]{64}$")),
        "source_seal":pa.Column(str,pa.Check.str_matches(r"^[0-9a-f]{64}$"),nullable=True),
        "task":pa.Column(str,pa.Check.isin(["detection","prediction","diagnosis","prevention"])),
        "unit":pa.Column(str,pa.Check.isin(["minute","episode","case","paired_workload"])),
        "group":pa.Column(str),"variant":pa.Column(str),"decision":pa.Column(str),
        "authority":pa.Column(bool,pa.Check.eq(False)),
        "metrics":pa.Column(checks=pa.Check(lambda m:isinstance(m,dict) and bool(m),element_wise=True)),
        "inference_cost_usd":pa.Column(nullable=True,checks=pa.Check(lambda s:s.isna().all(),ignore_na=False)),
    },strict=True,unique=["task","group","variant"])
    schema.validate(pd.DataFrame(cards))
    if len(cards)!=27:
        raise ValueError("Incomplete scorecard batch")


def record(card,seal):
    return dict(experiment="aiops94-"+card["task"],name=card["group"]+"-"+card["variant"],
                tags=dict(study="scorecards01",seal=seal,source=card["source"],
                          source_sha256=card["source_sha256"],source_seal=card["source_seal"] or "not_available",
                          decision=card["decision"],authority="false",inference_cost="not_measured"),
                params={k:card[k] for k in ("group","variant","unit")},
                metrics={k:v for k,v in card["metrics"].items() if v is not None},
                artifact=card)


def tracker(home):
    os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
    from mlflow import MlflowClient
    return MlflowClient(tracking_uri="sqlite:///"+(home/"tracking.sqlite").resolve().as_posix())


def publish_batch(home,result):
    cards = result["report"]["cards"]
    validate(cards)
    client = tracker(home)
    ids = set()
    for card in cards:
        row = record(card,result["seal"])
        name = row["experiment"]
        location = (home/"reports"/name).resolve().as_uri()
        experiment = client.get_experiment_by_name(name)
        if not experiment:
            client.create_experiment(name,artifact_location=location)
        elif experiment.artifact_location!=location:
            raise ValueError("Unexpected artifact location")
        ids.add(publish(client,row))
    if len(ids)!=len(cards):
        raise ValueError("Incomplete publication")
    return len(ids)


def run(home=HOME,*,now=None,force=False):
    """Coalesce missed checks of the same immutable inputs; never invent historical runs."""
    home.mkdir(parents=True,exist_ok=True)
    slot = int(time.time() if now is None else now)//3600
    with closing(sqlite3.connect(home/"schedule.sqlite",timeout=3)) as db,db:
        db.execute("CREATE TABLE IF NOT EXISTS completed (id INTEGER PRIMARY KEY, slot INTEGER, seal TEXT)")
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT slot,seal FROM completed WHERE id=1").fetchone()
        if prior and not force and slot<=prior[0]:
            return dict(status="current",seal=prior[1],authority=False)
        result = verify()
        count = publish_batch(home,result)
        missed = max(0,slot-prior[0]-1) if prior else 0
        db.execute("INSERT OR REPLACE INTO completed VALUES(1,?,?)",
                   (max(slot,prior[0]) if prior else slot,result["seal"]))
        return dict(status="published",cards=count,seal=result["seal"],missed_slots=missed,authority=False)


def scheduled(job=run):
    os.environ.setdefault("PREFECT_HOME",str(HOME/"prefect"))
    os.environ["PREFECT_SERVER_ANALYTICS_ENABLED"] = "false"
    os.environ["DO_NOT_TRACK"] = "1"
    from prefect import flow
    from prefect.settings import get_current_settings
    if get_current_settings().api.url:
        raise ValueError("Use the isolated local Prefect profile")
    return flow(name="aiops94-hourly",retries=2,retry_delay_seconds=2,persist_result=False)(job)
