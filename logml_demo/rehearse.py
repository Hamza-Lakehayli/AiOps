"""Capture a bounded real replay, retaining timing and counts, never messages."""

import argparse
import json
import os
import subprocess
from collections import Counter
from pathlib import Path
from time import monotonic, sleep

import numpy as np

from logml.v6_evidence import digest, publish
from .scenario import DEFAULT_SCENARIO
from .scoring import LiveScorer
from .service import RunService


def summary(run, wall, kafka_done, seen, max_depth, device, placement):
    shadow = run["qwen_shadow"]
    history = shadow.get("history", [])
    counts = shadow.get("counters", {})
    seconds = [item["seconds"] for item in history]
    fields = ("tick", "publication_cursor", "late", "after_replay", "lines", "status",
              "seconds", "stage", "rejection", "decision")
    publications = [{**{k: item[k] for k in fields if k in item},
                     "first_seen_wall_s": seen[item["tick"]]} for item in history]
    drained = (run["state"] == "completed" and not shadow.get("busy") and not counts.get("cancelled")
               and counts.get("scheduled", 0) == len(history) and run["logs_consumed"] == counts.get("lines_analyzed"))
    return dict(run_id=run["run_id"], state=run["state"], logs=run["logs_consumed"], decisions=run["decisions"],
                kafka_done_s=kafka_done, wall_s=wall, max_pending=max_depth, counts=counts, drained=drained,
                runtime=shadow.get("runtime"), embedding_device=device, ollama_ps=placement, publications=publications,
                valid=sum(row["status"] == "valid" for row in history),
                rejection_counts=dict(Counter(f"{row['stage']}:{row['rejection']}" for row in history if "rejection" in row)),
                p50_p95_s=np.percentile(seconds, [50, 95]).tolist() if seconds else None,
                expired_as_current=bool((shadow.get("current") or {}).get("late")),
                qwen_warnings=[w for w in run["warning_timing"]["recent"] if w["variant"] == "qwen"])


def rehearse(mode, minutes):
    device = None

    def load(artifacts, *, location):
        nonlocal device
        scorer = LiveScorer.load(artifacts, location=location,
                                 embedding_device=os.getenv("LOGML_DEMO_EMBEDDING_DEVICE", "auto"))
        device = str(scorer.encoder.device)
        return scorer

    service = RunService(scorer_loader=load)
    started = monotonic()
    seen, peak, kafka_done, placement = {}, 0, None, None
    try:
        run = service.start(mode=mode)
        while True:
            run = service.get_run(run["run_id"])
            wall = round(monotonic() - started, 3)
            shadow = run["qwen_shadow"]
            peak = max(peak, shadow.get("pending", 0))
            for item in shadow.get("history", []):
                seen.setdefault(item["tick"], wall)
            if placement is None and seen and shadow.get("busy"):
                try:
                    placement = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=5,
                                               check=True).stdout.strip()
                except (OSError, subprocess.SubprocessError):
                    placement = "unavailable"
            if run["state"] == "completed" and kafka_done is None:
                kafka_done = wall
            if run["state"] in ("stopped", "failed") or (kafka_done is not None and not shadow.get("busy")):
                break
            if wall >= minutes * 60:
                run = service.stop(run["run_id"])
                break
            sleep(0.5)
    finally:
        service.shutdown(timeout=5)
    return summary(run, wall, kafka_done, seen, peak, device, placement)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("models", "full"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout-minutes", type=int, default=120)
    args = parser.parse_args()
    inputs = dict(mode=args.mode, timeout=args.timeout_minutes, scenario=digest(DEFAULT_SCENARIO),
                  code={p.name: digest(p) for p in Path(__file__).parent.glob("*.py")})
    result = publish(args.out, inputs, lambda _: rehearse(args.mode, args.timeout_minutes))
    print(json.dumps({k: v for k, v in result.items() if k not in ("publications", "qwen_warnings", "runtime")}))
    if result["state"] != "completed" or (args.mode == "full" and not result["drained"]):
        raise SystemExit("Incomplete rehearsal; inspect the redacted report")
