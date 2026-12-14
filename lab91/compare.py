"""Publish a small, non-operational comparison on the same held-out synthetic FIFO."""

import argparse

from lab7 import evidence, replay, selection, truth, workloads
from lab75 import fit, protocol, telemetry
from ops7.models import predict
from ops75 import features, forecast
from ops86.predictions import model_rows

OUTPUT = evidence.ROOT/"ops86/static/forecast-example.json"


def compare():
    root = workloads.study_path("pilot02")
    other = protocol.study("reliability01")
    report,legacy = selection.load(root)
    trained,candidate = fit.load(other)
    record = next(r for r in evidence.read(root/"protocol/report.json")["records"]
                  if r["profile"]=="rising_demand" and r["split"]=="test" and r["repeat"]==0)
    tape = workloads.regenerate(record)
    run = replay.simulate(tape)
    # Each extractor consumes only its own trailing window at the shared tick.
    rows = replay.snapshots(tape,run)
    recent = {r["tick"]:r["features"] for r in features.snapshots(telemetry.collect(run))}
    rows = [r for r in rows if record["start"]<=r["tick"]<=record["start"]+960]
    before = predict(legacy,[r["features"] for r in rows])
    after = forecast.score(candidate,[recent[r["tick"]] for r in rows])
    snapshots = []
    for row,old,new in zip(rows,before,after,strict=True):
        snapshots.append(dict(tick=row["tick"],depth=row["features"]["depth"],
                              models=model_rows(old,report["policy"],new,trained["policy"]["selected"])))
    # Join the independent outcome only after all scores are final.
    event, = [e for e in truth.episodes(run.attempts,run.jobs(),0,run.end)["episodes"]
              if e["family"]=="fulfilment_delay"]
    return dict(synthetic=True,authority=False,workload=tape.digest,observations=snapshots,
                outcome=event,fit_v7=evidence.verify(root/"fit"),fit_v75=evidence.verify(other/"fit"))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    data = compare()
    if parser.parse_args().verify:
        if evidence.read(OUTPUT)!=data:
            raise ValueError("Replay differs from published comparison")
    else:
        evidence.write(OUTPUT,data)
    print(len(data["observations"]),"synthetic snapshots",evidence.digest(OUTPUT))
