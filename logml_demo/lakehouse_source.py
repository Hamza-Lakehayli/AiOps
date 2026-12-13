"""Read and verify a bounded, committed Silver export before replay."""

import hashlib
import json
from pathlib import Path

from .replay import EnvelopeValidator


def load_export(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != 1 or manifest["source"] != "delta-silver":
        raise ValueError("Unsupported Silver export")
    scenario = manifest["scenario"]
    validator = EnvelopeValidator(manifest["run_id"], scenario["location"],
                                  scenario["warmup_start_epoch"], scenario["visible_end_epoch_exclusive"])
    digest = hashlib.sha256()
    logs = []
    with (directory / "envelopes.jsonl").open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = validator.accept(line)
            if row["kind"] == "log":
                logs.append(dict(ts=row["ts"], **row["event"]))
    if digest.hexdigest() != manifest["sha256"] or not validator.ended:
        raise ValueError("Incomplete or modified Silver export")
    if scenario.get("logs_total") != len(logs):
        raise ValueError("Silver export does not match the expected log count")
    return scenario, logs
