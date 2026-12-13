"""Local coverage alarms independent of Kafka and the model process."""

import json
import sqlite3
import time

from .store import health
from .windows import SignalWindows


def inspect(path, scope, services, now, capacity=100000):
    state = health(path, now, capacity)
    windows = SignalWindows(path, services).snapshot(scope, now)
    alarms = []
    if state["components"].get("stream") != "ready":
        alarms.append("stream_unavailable")
    if state["oldest_s"] > 10:
        alarms.append("delivery_delay")
    if state["pending"] >= capacity:
        alarms.append("buffer_full")
    for service in services:
        view = windows[60]
        beats = view["metrics"].get((service,"heartbeat"), [])
        if not beats or now-beats[-1][0] >= 10:
            alarms.append(f"{service}:heartbeat")
        if service in view["gaps"] or view["quality"][service]=="partial":
            alarms.append(f"{service}:gap")
    return {"at":now, "alarms":sorted(alarms), "quality":windows[60]["quality"], "state":state}


def watchdog(path, scope, services, stop):
    target = path.parent/"coverage.json"
    while not stop.is_set():
        try:
            record = inspect(path,scope,services,time.time())
        except sqlite3.Error:
            record = dict(at=time.time(),alarms=["storage_unavailable"])
        try:
            temp = target.with_suffix(".new")
            temp.write_text(json.dumps(record), encoding="utf-8")
            temp.replace(target)
        except OSError:
            print("Coverage report unavailable", flush=True)
        stop.wait(5)
